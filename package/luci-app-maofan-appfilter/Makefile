include $(TOPDIR)/rules.mk

PKG_NAME:=luci-app-maofan-appfilter
PKG_VERSION:=1.0.0
PKG_RELEASE:=1
PKG_LICENSE:=Apache-2.0
PKG_MAINTAINER:=maofan-Fanchmwrt integration

LUCI_TITLE:=MaoFan application and browsing activity panel
LUCI_DEPENDS:=+luci-theme-maofan
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

define Package/$(PKG_NAME)/postinst
#!/bin/sh
if [ -x /etc/init.d/rpcd ]; then
	/etc/init.d/rpcd restart >/dev/null 2>&1
fi
exit 0
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
