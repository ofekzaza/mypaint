# Maintainer: ofekzaza <https://github.com/ofekzaza>

pkgname=mypaint
pkgver=0.2.0
pkgrel=1
pkgdesc="MS Paint clone for Omarchy Linux / Hyprland"
arch=('any')
url="https://github.com/ofekzaza/mypaint"
license=('MIT')
depends=(
    'pyside6'
    'python'
    'qt6-svg'
    'qt6-wayland'
)
makedepends=(
    'python-build'
    'python-hatchling'
    'python-installer'
)
optdepends=(
    'wl-clipboard: keep a copied picture after the window is closed'
    'xdg-desktop-portal: file dialogs of the desktop'
)
source=("$pkgname-$pkgver.tar.gz::$url/archive/v$pkgver.tar.gz")
sha256sums=('SKIP')

build() {
    cd "$pkgname-$pkgver"
    python -m build --wheel --no-isolation
}

package() {
    cd "$pkgname-$pkgver"
    python -m installer --destdir="$pkgdir" dist/*.whl

    install -Dm644 mypaint.desktop "$pkgdir/usr/share/applications/mypaint.desktop"
    install -Dm644 mypaint.svg "$pkgdir/usr/share/icons/hicolor/scalable/apps/mypaint.svg"
    install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
