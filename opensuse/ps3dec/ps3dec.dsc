Format: 3.0 (quilt)
Source: ps3dec
Binary: ps3dec
Architecture: amd64 arm64
Version: 3.0.0-1
Maintainer: gmipf <gmipf64@gmail.com>
Homepage: https://github.com/Redrrx/ps3dec
Standards-Version: 4.6.2
Build-Depends: debhelper-compat (= 13), cargo (>= 1.91) | cargo-1.91 | cargo-1.97, rustc (>= 1.91) | rustc-1.91 | rustc-1.97, gcc, openssl
DEBTRANSFORM-RELEASE: 1
DEBTRANSFORM-TAR: ps3dec-3.0.0-vendored.tar.xz
DEBTRANSFORM-FILES-TAR: debian.tar.gz
