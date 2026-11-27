"""Tests for check_ipxe_menu: the plugin runs against a small HTTP server on localhost."""
import http.server
import os
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(os.path.dirname(HERE), "check_ipxe_menu")

OK, WARNING, CRITICAL, UNKNOWN = 0, 1, 2, 3


class NoHeadHandler(http.server.SimpleHTTPRequestHandler):
    """Refuses HEAD like some servers do, answers ranged GETs."""

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.send_error(405)

    def do_GET(self):
        header = self.headers.get("Range")
        path = self.translate_path(self.path)
        if header and os.path.isfile(path):
            size = os.path.getsize(path)
            self.send_response(206)
            self.send_header("Content-Range", "bytes 0-0/%d" % size)
            self.send_header("Content-Length", "1")
            self.end_headers()
            self.wfile.write(b"x")
        else:
            super().do_GET()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server:
    def __init__(self, directory, handler=QuietHandler):
        def make(*args, **kwargs):
            return handler(*args, directory=directory, **kwargs)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), make)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def run(*args):
    result = subprocess.run([sys.executable, "-B", PLUGIN] + list(args), capture_output=True, text=True)
    return result.returncode, result.stdout.strip(), result.stderr


class Fixture(unittest.TestCase):
    handler = QuietHandler

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name
        self.server = Server(self.root, self.handler)
        self.base = self.server.base

    def tearDown(self):
        self.server.close()
        self.temp.cleanup()

    def put(self, name, content=b"data"):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(content if isinstance(content, bytes) else content.encode())

    def menu(self, text, name="boot.ipxe"):
        self.put(name, "#!ipxe\n" + text.replace("@BASE@", self.base))
        return self.base + "/" + name

    def check(self, text, *args):
        return run("-u", self.menu(text), *args)


class MenuTests(Fixture):
    def test_grml_memtest_and_windows(self):
        for name in ("grml/vmlinuz", "grml/initrd.img", "grml/grml.squashfs", "memtest/memtest64.efi",
                     "win/wimboot", "win/boot.wim", "win/BCD", "win/boot.sdi", "win/bootmgr.efi"):
            self.put(name)
        code, out, _ = self.check("""
set base @BASE@
menu Boot menu
item --key g grml GRML live system
item --gap -- Tools
item memtest Memtest86+
item win Windows 11 Setup
choose target && goto ${target}
:grml
kernel ${base}/grml/vmlinuz boot=live fetch=${base}/grml/grml.squashfs
initrd ${base}/grml/initrd.img
boot
:memtest
chain ${base}/memtest/memtest64.efi
:win
kernel ${base}/win/wimboot
initrd -n BCD ${base}/win/BCD BCD
initrd -n boot.sdi ${base}/win/boot.sdi boot.sdi
initrd -n bootmgr.efi ${base}/win/bootmgr.efi bootmgr.efi
initrd -n boot.wim ${base}/win/boot.wim boot.wim
boot
""", "-v")
        self.assertEqual(code, OK, out)
        self.assertIn("menu with 3 entries and all 9 boot files there", out)
        self.assertIn("GRML live system, Memtest86+, Windows 11 Setup", out)
        self.assertIn("files=9;;;0", out)

    def test_missing_file_is_critical(self):
        self.put("a/vmlinuz")
        code, out, _ = self.check("kernel @BASE@/a/vmlinuz\ninitrd @BASE@/a/initrd.img\n")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("1 of 2 boot files missing", out)
        self.assertIn("initrd.img: HTTP 404", out)

    def test_empty_file_is_critical(self):
        self.put("a/vmlinuz", b"")
        code, out, _ = self.check("kernel @BASE@/a/vmlinuz\n")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("empty", out)

    def test_relative_names_resolve_against_the_menu(self):
        self.put("vmlinuz")
        self.put("sub/initrd.img")
        code, out, _ = self.check("kernel vmlinuz\ninitrd sub/initrd.img\n")
        self.assertEqual(code, OK, out)
        self.assertIn("2 boot files", out)

    def test_names_after_the_file_are_not_files(self):
        self.put("win/wimboot")
        self.put("win/BCD")
        code, out, _ = self.check("kernel @BASE@/win/wimboot\ninitrd @BASE@/win/BCD BCD\n")
        self.assertEqual(code, OK, out)
        self.assertIn("2 boot files", out)

    def test_options_and_their_values_are_skipped(self):
        self.put("a/boot.wim")
        code, out, _ = self.check("initrd --name boot.wim --timeout 5 @BASE@/a/boot.wim boot.wim\n")
        self.assertEqual(code, OK, out)
        self.assertIn("1 boot files", out)

    def test_conditions_on_one_line(self):
        self.put("a.efi")
        code, out, _ = self.check("iseq ${platform} efi && chain @BASE@/a.efi || chain @BASE@/b.kpxe\n")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("b.kpxe: HTTP 404", out)
        self.assertIn("1 of 2", out)

    def test_variables_are_expanded_in_order(self):
        self.put("x/y/vmlinuz")
        code, out, _ = self.check("set a @BASE@\nset b ${a}/x\nkernel ${b}/y/vmlinuz\n")
        self.assertEqual(code, OK, out)

    def test_unresolved_variable_is_a_warning_and_defined_with_d(self):
        self.put("vmlinuz")
        code, out, _ = self.check("kernel http://${next-server}/vmlinuz\n")
        self.assertEqual(code, WARNING, out)
        self.assertIn("next-server", out)
        host = self.base.split("//")[1]
        code, out, _ = self.check("kernel http://${next-server}/vmlinuz\n", "-D", "next-server=" + host)
        self.assertEqual(code, OK, out)

    def test_other_schemes_are_not_checked(self):
        self.put("vmlinuz")
        code, out, _ = self.check("kernel vmlinuz\nchain tftp://192.0.2.1/x.efi\nsanboot iscsi:192.0.2.1::::iqn.x\n")
        self.assertEqual(code, OK, out)
        self.assertIn("1 boot files", out)

    def test_other_schemes_with_variables_are_not_a_warning(self):
        self.put("vmlinuz")
        code, out, _ = self.check("kernel vmlinuz\nchain tftp://${next-server}/pxelinux.0\n")
        self.assertEqual(code, OK, out)

    def test_directory_url_with_dir_file(self):
        self.put("vmlinuz")
        self.put("sys/x86_64/airootfs.sfs")
        text = "kernel vmlinuz archiso_http_srv=@BASE@/sys/ ip=dhcp\n"
        code, out, _ = self.check(text)
        self.assertEqual(code, OK, out)
        self.assertIn("1 boot files", out)
        code, out, _ = self.check(text, "--dir-file", "x86_64/airootfs.sfs")
        self.assertEqual(code, OK, out)
        self.assertIn("2 boot files", out)
        code, out, _ = self.check(text, "--dir-file", "x86_64/airootfs.sha512")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("airootfs.sha512: HTTP 404", out)

    def test_also(self):
        self.put("vmlinuz")
        code, out, _ = self.check("kernel vmlinuz\n", "--also", "extra.iso")
        self.assertEqual(code, CRITICAL, out)
        code, out, _ = self.check("kernel vmlinuz\n", "--also", "vmlinuz")
        self.assertEqual(code, OK, out)

    def test_follow_chained_scripts(self):
        self.put("vmlinuz")
        self.put("sub.ipxe", "#!ipxe\nkernel @BASE@/vmlinuz\nkernel @BASE@/missing\n".replace("@BASE@", self.base))
        text = "chain @BASE@/sub.ipxe\n"
        code, out, _ = self.check(text)
        self.assertEqual(code, OK, out)
        code, out, _ = self.check(text, "--follow")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("missing: HTTP 404", out)

    def test_follow_does_not_loop(self):
        self.put("a.ipxe", "#!ipxe\nchain %s/b.ipxe\n" % self.base)
        self.put("b.ipxe", "#!ipxe\nchain %s/a.ipxe\n" % self.base)
        code, out, _ = run("-u", self.base + "/a.ipxe", "--follow")
        self.assertEqual(code, OK, out)

    def test_not_an_ipxe_script(self):
        self.put("boot.ipxe", "<html>hello</html>")
        code, out, _ = run("-u", self.base + "/boot.ipxe")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("is not an iPXE script", out)

    def test_no_files_in_the_menu(self):
        code, out, _ = self.check("echo nothing here\n")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("no boot files", out)

    def test_menu_missing(self):
        code, out, _ = run("-u", self.base + "/nope.ipxe")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("HTTP 404", out)

    def test_server_down(self):
        self.server.close()
        code, out, _ = run("-u", self.base + "/boot.ipxe", "-t", "2")
        self.assertEqual(code, CRITICAL, out)
        self.server = Server(self.root)  # for tearDown

    def test_many_problems_are_cut_off(self):
        code, out, _ = self.check("".join("kernel @BASE@/m%d\n" % i for i in range(8)))
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("8 of 8 boot files missing", out)
        self.assertIn("and 3 more", out)

    def test_imgexec_and_boot_names_are_not_fetched(self):
        self.put("wimboot")
        code, out, _ = self.check("imgfetch @BASE@/wimboot\nimgexec wimboot\nboot wimboot\n")
        self.assertEqual(code, OK, out)
        self.assertIn("1 boot files", out)


class NoHeadTests(Fixture):
    handler = NoHeadHandler

    def test_falls_back_to_a_ranged_get(self):
        self.put("vmlinuz", b"0123456789")
        code, out, _ = self.check("kernel vmlinuz\n")
        self.assertEqual(code, OK, out)
        self.assertIn("size=10B", out)

    def test_missing_file_still_found(self):
        code, out, _ = self.check("kernel nothing\n")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("HTTP 404", out)


class CommandLineTests(unittest.TestCase):
    def test_url_is_required_and_the_error_is_unknown(self):
        code, _, err = run()
        self.assertEqual(code, UNKNOWN)
        self.assertIn("--url", err)

    def test_bad_define_is_unknown(self):
        code, out, _ = run("-u", "http://127.0.0.1:9/boot.ipxe", "-D", "nonsense")
        self.assertEqual(code, UNKNOWN, out)

    def test_version(self):
        code, out, _ = run("-V")
        self.assertEqual(code, 0)
        self.assertIn("check_ipxe_menu", out)


if __name__ == "__main__":
    unittest.main()
