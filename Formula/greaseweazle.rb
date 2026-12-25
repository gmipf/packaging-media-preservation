# Greaseweazle's command line tool gw for macOS, built from the same source
# tarball as the Linux packages: upstream's release without the Teledisk
# decompressor that is not freely licensed, plus the pinned sdists of bitarray,
# crcmod and pyserial in vendor/ (scripts/python-vendor-tarball.sh). The patch
# after __END__ is fedora/greaseweazle/greaseweazle-no-td02imd.patch byte for
# byte; scripts/lint.sh compares the two.
#
# Everything goes into a virtualenv of Homebrew's Python in libexec, without
# the system's site-packages and so without the user's: no package installed
# with pip or through Homebrew can shadow the versions gw was built and tested
# with. certifi comes from its Homebrew formula, which carries Homebrew's CA
# store; the virtualenv names its directory. requests and what it needs are the
# resources below. Their releases are not in any spec: scripts/brew-pypi.py
# picks the newest ones every hour (watch-greaseweazle.yml), and the Python
# Homebrew builds certifi for.
#
# The release follows fedora/greaseweazle/greaseweazle.spec (scripts/brew-sync.py).
class Greaseweazle < Formula
  include Language::Python::Virtualenv

  desc "Read and write floppy disks at the flux level with a Greaseweazle"
  homepage "https://github.com/keirf/greaseweazle"
  url "https://github.com/gmipf/packaging-media-preservation/releases/download/greaseweazle-vendored-1.23-2/greaseweazle-1.23-vendored.tar.xz"
  sha256 "e09fdc6b8e80d2d22fcbfdab87dac9cc281a5cde540c218b7a8c1fbfadd090d4"
  license all_of: ["Unlicense", "PSF-2.0", "MIT", "BSD-3-Clause"]
  revision 2

  depends_on "certifi"
  depends_on "python@3.15"

  resource "charset-normalizer" do
    url "https://files.pythonhosted.org/packages/c2/c3/cae6d3bdefd96a941ffc247c714ac4babc488a69012e11c058f6c17c6c47/charset_normalizer-3.5.3.tar.gz"
    sha256 "a250888753faa289e2997962fbb17c4960cbdb58575533ca6fceee68c224bdff"
  end

  resource "idna" do
    url "https://files.pythonhosted.org/packages/f4/93/83426e4c44739bb1a111a50d9bbb4a6153da9626b0a662a5abf646d95a02/idna-3.22.tar.gz"
    sha256 "136575f565152762663bf6bd8c7f11b78fc2e31c9b7bc2305c5a7bc61b7788ed"
  end

  resource "requests" do
    url "https://files.pythonhosted.org/packages/ac/c3/e2a2b89f2d3e2179abd6d00ebd70bff6273f37fb3e0cc209f48b39d00cbf/requests-2.34.2.tar.gz"
    sha256 "f288924cae4e29463698d6d60bc6a4da69c89185ad1e0bcc4104f584e960b9ed"
  end

  resource "urllib3" do
    url "https://files.pythonhosted.org/packages/d4/a4/bbf89623456fed491a6620fb1983795ae40d3bdd29baa3816895f4047240/urllib3-2.8.1.tar.gz"
    sha256 "e7d3300530d62cdca7358781619e2d9ec169098e948ec0a2c5bef45b652f6b95"
  end

  # Drops td0_lzss.c from the build (see the patch's description).
  patch :DATA

  def install
    # setup.py asks setuptools_scm for the version, which reads it from git;
    # the tarball has no .git. inreplace fails the build if the line moved.
    inreplace "setup.py", "from setuptools_scm import get_version",
                          "get_version = lambda: '#{version}'"
    venv = virtualenv_create(libexec, "python3.15", system_site_packages: false)
    venv.pip_install Dir["vendor/*.tar.gz"]
    venv.pip_install resources
    venv.pip_install_and_link buildpath
  end

  test do
    # The compiled routines load (without them gw only warns, and runs), and
    # every module comes from this keg, certifi from its formula.
    system libexec/"bin/python", "-c", <<~PYTHON, libexec, formula_opt_prefix("certifi")
      import importlib, sys
      from greaseweazle import optimised
      from greaseweazle.optimised import optimised as ext
      import bitarray, certifi, requests, serial
      # The submodule itself: the package's __init__ rebinds the name crcmod.crcmod.
      crc = importlib.import_module("crcmod.crcmod")
      assert optimised.enabled, "greaseweazle: compiled routines not loaded"
      assert crc._usingExtension, "crcmod: C extension not loaded"
      for m in (ext, bitarray, crc, serial, requests):
          assert m.__file__.startswith(sys.argv[1] + "/"), m.__file__ + " is not from " + sys.argv[1]
      assert certifi.__file__.startswith(sys.argv[2] + "/"), certifi.__file__ + " is not from " + sys.argv[2]
      print("compiled routines loaded; bitarray", bitarray.__version__, "requests", requests.__version__)
    PYTHON

    # The list of actions imports every action, `info` and `update` with requests.
    actions = shell_output("#{bin}/gw --help 2>&1", 1)
    %w[info read write convert erase update].each { |a| assert_match(/^  #{a} /, actions) }

    # Test images in three disk formats to a flux image and back: IBM PC MFM,
    # Amiga and Commodore 64 GCR, decoded by the compiled routines.
    {
      "ibm.1440"       => ["img", 1_474_560],
      "amiga.amigados" => ["adf", 901_120],
      "commodore.1541" => ["d64", 196_608],
    }.each do |format, (ext, size)|
      image = Random.new(1923).bytes(size)
      (testpath/"in.#{ext}").binwrite(image)
      system bin/"gw", "convert", "--format=#{format}", "in.#{ext}", "mid.scp"
      system bin/"gw", "convert", "--format=#{format}", "mid.scp", "back.#{ext}"
      # The flux image is not the sector image under another name.
      assert_operator (testpath/"mid.scp").size, :>, size
      assert_equal image, (testpath/"back.#{ext}").binread, "#{format}: not back byte for byte"
    end
  end
end

__END__
Description: Build without td0_lzss.c, which is not freely licensed
 src/greaseweazle/optimised/td0_lzss.c is Dave Dunfield's TD02IMD code,
 "All rights reserved", so the source tarball leaves it out
 (scripts/python-vendor-tarball.sh in the packaging repo), as Debian's does.
 This patch drops it from the C extension's sources and its entry point from
 optimised.c, and makes gw refuse a Teledisk image that uses advanced
 compression with a message, instead of failing on the missing function.
 Every other Teledisk image is read as before.
Author: gmipf <gmipf64@gmail.com>
Forwarded: not-needed

diff -ru a/setup.py b/setup.py
--- a/setup.py
+++ b/setup.py
@@ -31,8 +31,7 @@
                                'src/greaseweazle/optimised/apple_gcr_6a2.c',
                                'src/greaseweazle/optimised/apple2.c',
                                'src/greaseweazle/optimised/c64.c',
-                               'src/greaseweazle/optimised/mac.c',
-                               'src/greaseweazle/optimised/td0_lzss.c'],
+                               'src/greaseweazle/optimised/mac.c'],
                     extra_compile_args = extra_compile_args)
       ],
       entry_points= {
diff -ru a/src/greaseweazle/image/td0.py b/src/greaseweazle/image/td0.py
--- a/src/greaseweazle/image/td0.py
+++ b/src/greaseweazle/image/td0.py
@@ -39,8 +39,10 @@

         if sig == b'td':
             print('TD0: Advanced compression')
-            error.check(optimised.enabled,
-                        'TD0: Decompression requires optimised C extension')
+            # The decompressor (TD02IMD, td0_lzss.c) is not freely licensed
+            # and is left out of this build, as in Debian's.
+            error.check(False, 'TD0: Images with advanced compression are'
+                        ' not supported by this build')
             dat = dat[:12] + optimised.td0_unpack(dat[12:])

         # data_rate[7] = global FM flag
diff -ru a/src/greaseweazle/optimised/optimised.c b/src/greaseweazle/optimised/optimised.c
--- a/src/greaseweazle/optimised/optimised.c
+++ b/src/greaseweazle/optimised/optimised.c
@@ -447,32 +447,6 @@
     return out;
 }

-uint8_t *td0_unpack(uint8_t *packeddata, unsigned int size,
-                    unsigned int *unpacked_size);
-
-static PyObject *
-py_td0_unpack(PyObject *self, PyObject *args)
-{
-    Py_buffer in;
-    PyObject *out_obj = NULL;
-    unsigned int out_len;
-    uint8_t *out;
-
-    if (!PyArg_ParseTuple(args, "y*", &in))
-        return NULL;
-
-    out = td0_unpack((uint8_t *)in.buf, in.len, &out_len);
-    if (out == NULL)
-        goto fail;
-
-    out_obj = PyBytes_FromStringAndSize((char *)out, out_len);
-    free(out);
-
-fail:
-    PyBuffer_Release(&in);
-    return out_obj;
-}
-
 static PyMethodDef modulefuncs[] = {
     { "flux_to_bitcells", flux_to_bitcells, METH_VARARGS, NULL },
     { "decode_flux", decode_flux, METH_VARARGS, NULL },
@@ -484,7 +458,6 @@
     { "encode_c64_gcr", py_encode_c64_gcr, METH_VARARGS, NULL },
     { "decode_apple2_sector", py_decode_apple2_sector, METH_VARARGS, NULL },
     { "encode_apple2_sector", py_encode_apple2_sector, METH_VARARGS, NULL },
-    { "td0_unpack", py_td0_unpack, METH_VARARGS, NULL },
     { NULL }
 };

