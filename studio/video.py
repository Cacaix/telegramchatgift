"""Portrait export presets shared by the scene compiler, encoder and Mini App."""

from typing import NamedTuple


class Device(NamedTuple):
    name: str
    width: int
    height: int

    def for_export(self, even_width: bool) -> "Device":
        if even_width and self.width % 2:
            return self._replace(width=self.width + 1)
        return self


DEVICES = {
    "original": Device("Исходный", 720, 1600),
    "social-9-16": Device("Для соцсетей · 9:16", 1080, 1920),
    "iphone-17-pro-max": Device("iPhone 17 Pro Max", 1320, 2868),
    "iphone-17-pro": Device("iPhone 17 Pro", 1206, 2622),
    "iphone-17": Device("iPhone 17", 1206, 2622),
    "iphone-16-pro-max": Device("iPhone 16 Pro Max", 1320, 2868),
    "iphone-16-pro": Device("iPhone 16 Pro", 1206, 2622),
    "iphone-16-plus": Device("iPhone 16 Plus", 1290, 2796),
    "iphone-16": Device("iPhone 16", 1179, 2556),
    "iphone-16e": Device("iPhone 16e", 1170, 2532),
    "iphone-15-pro-max": Device("iPhone 15 Pro Max", 1290, 2796),
    "iphone-15-pro": Device("iPhone 15 Pro", 1179, 2556),
    "iphone-15-plus": Device("iPhone 15 Plus", 1290, 2796),
    "iphone-15": Device("iPhone 15", 1179, 2556),
    "iphone-14-pro-max": Device("iPhone 14 Pro Max", 1290, 2796),
    "iphone-14-pro": Device("iPhone 14 Pro", 1179, 2556),
    "iphone-14": Device("iPhone 14", 1170, 2532),
    "iphone-13-pro": Device("iPhone 13 Pro", 1170, 2532),
    "iphone-13": Device("iPhone 13", 1170, 2532),
    "iphone-12-pro": Device("iPhone 12 Pro", 1170, 2532),
    "iphone-12": Device("iPhone 12", 1170, 2532),
    "iphone-11": Device("iPhone 11", 828, 1792),
    "iphone-xr": Device("iPhone XR", 828, 1792),
    "iphone-se-3": Device("iPhone SE (3-го поколения)", 750, 1334),
    "iphone-se-2": Device("iPhone SE (2-го поколения)", 750, 1334),
}
FPS = (24, 30, 60)


def viewport(device: Device, keyboard: str) -> tuple[int, int]:
    """Logical Android surface. A short display with an IME needs room for gift cards."""
    # At this width the usable height above FlorisBoard also fits Telegram's
    # taller collectible card. The IME keeps its original aspect ratio.
    width = 1024 if keyboard != "off" and device.height < 2 * device.width else 720
    return width, (device.height * width + device.width // 2) // device.width
