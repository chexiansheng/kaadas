# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""Fetch only public HTTPS thumbnails without session credentials."""

import io
import ipaddress
import socket

import aiohttp
from PIL import Image, ImageOps
from yarl import URL


class PublicDNS(aiohttp.abc.AbstractResolver):
    def __init__(self):
        self.resolver = aiohttp.ThreadedResolver()

    async def resolve(self, host, port=0, family=socket.AF_INET):
        records = await self.resolver.resolve(host, port, family)
        if not records or any(not public(x["host"]) for x in records):
            raise OSError("Non-public destination")
        return records

    async def close(self):
        await self.resolver.close()


def public(address):
    ip = ipaddress.ip_address(address)
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback)


def allowed(link):
    if not isinstance(link, str):
        return False
    try:
        url = URL(link)
        if url.scheme != "https" or not url.host or url.user is not None or url.port != 443:
            return False
        try:
            return public(url.host)
        except ValueError:
            return "." in url.host and not url.host.lower().endswith((".local", ".lan", ".localhost"))
    except (ValueError, UnicodeError):
        return False


async def fetch(link):
    if not allowed(link):
        return None
    resolver = PublicDNS()
    try:
        connector = aiohttp.TCPConnector(resolver=resolver)
        async with aiohttp.ClientSession(
            connector=connector, cookie_jar=aiohttp.DummyCookieJar()
        ) as session:
            async with session.get(
                link, timeout=aiohttp.ClientTimeout(total=10), allow_redirects=False
            ) as result:
                if result.status != 200:
                    return None
                buf = bytearray()
                async for part in result.content.iter_chunked(65536):
                    buf.extend(part)
                    if len(buf) > 5000000:
                        return None
                return bytes(buf)
    finally:
        await resolver.close()


def jpeg(blob, rotation):
    if blob:
        with Image.open(io.BytesIO(blob), formats=("JPEG", "PNG", "WEBP")) as pic:
            if pic.width * pic.height > 12000000:
                return None
            rgb = ImageOps.exif_transpose(pic).convert("RGB")
            out = io.BytesIO()
            rgb.rotate(rotation, expand=True).save(out, format="JPEG", quality=88)
            return out.getvalue()
