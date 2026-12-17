# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""Client for owner-initiated sign-in and four read feeds."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import time
import uuid

import aiohttp
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from .catalog import ident

HOST = "https://app.kaadas.com:34000"
UA = "KaadasLock/6.21.0 (iPhone)"
CLIENT = "6.21.0.7"
ROUTES = {
    "inventory": "user/findAllBindDevice",
    "action": "record/operation/list",
    "visitor": "record/operation/visit",
    "warning": "record/operation/alarm",
}


class Failure(Exception):
    """Only constant error classifications cross the transport boundary."""


class Expired(Failure):
    pass


def compact(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


async def request(session, path, headers, *, body=None, query=None, picture=False):
    kwargs = {
        "headers": dict(headers),
        "allow_redirects": False,
        "timeout": aiohttp.ClientTimeout(total=14),
    }
    if body is not None:
        kwargs["data"] = compact(body).replace("/", r"\/").encode()
        kwargs["headers"]["Content-Type"] = "application/json"
    try:
        async with session.request(
            "GET" if body is None else "POST", HOST + "/app/" + path, params=query, **kwargs
        ) as response:
            if response.status == 401:
                raise Expired("auth")
            if response.status != 200:
                raise Failure({403: "denied", 429: "limited"}.get(response.status, "http"))
            data = bytearray()
            async for buf in response.content.iter_chunked(32768):
                data.extend(buf)
                if len(data) > (200000 if picture else 4000000):
                    raise Failure("oversize")
            if picture:
                if data[:2] != b"\xff\xd8":
                    raise Failure("captcha")
                return bytes(data)
            try:
                obj = json.loads(data)
            except (ValueError, UnicodeError):
                raise Failure("schema") from None
            if not isinstance(obj, dict):
                raise Failure("schema")
            return obj
    except TimeoutError:
        raise Failure("timeout") from None
    except (aiohttp.ClientError, OSError, ValueError, UnicodeError):
        raise Failure("transport") from None


def devices(data):
    if not isinstance(data, dict) or not isinstance(data.get("wifiList"), list):
        raise Failure("schema")
    found = {}
    for row in data["wifiList"]:
        if not isinstance(row, dict):
            continue
        sn = str(row.get("wifiSN") or "").strip()
        if not sn:
            continue
        key = ident(sn)
        if key in found:
            raise Failure("duplicate")
        # Product metadata can describe the sale name and function set, never state or identity.
        catalogue = data.get("productInfoList")
        if isinstance(catalogue, list) and row.get("deviceID"):
            candidates = [
                p for p in catalogue if isinstance(p, dict) and p.get("deviceID") == row["deviceID"]
            ]
            if len(candidates) == 1:
                row = dict(row)
                for prop in (
                    "productModel",
                    "productModelName",
                    "saleModel",
                    "productModelFromProducts",
                    "productModelFromProductsSimple",
                    "functionSet",
                    "featureSetSubset",
                ):
                    if not row.get(prop) and candidates[0].get(prop):
                        row[prop] = candidates[0][prop]
        found[key] = row
    if data["wifiList"] and not any(isinstance(row, dict) for row in data["wifiList"]):
        raise Failure("schema")
    return found


def defaults(config, source):
    return {
        "token": config["token"],
        "User-Agent": config["agent"],
        "phoneName": config["phone"],
        "lang": "zh_CN",
        "reqSource": "app",
        "ver": "20231127" if source in ("inventory", "warning") else "20230913",
    }


def resolved(config, options, source, key=None):
    values = defaults(config, source)
    layers = [options.get("headers", {})]
    if key and source != "inventory":
        layers.append(options.get("per_lock", {}).get(key, {}).get("headers", {}))
    for layer in layers:
        for k, v in layer.get(source, {}).items():
            if k in values and v:
                values[k] = v
    return values


class Reader:
    def __init__(self, session, account, overrides=None, per_lock=None):
        self.session = session
        self.account = account
        self.options = {"headers": overrides or {}, "per_lock": per_lock or {}}
        self.limit = asyncio.Semaphore(4)

    async def read(self, source, sn=None, page=1):
        config = self.account
        headers = resolved(config, self.options, source, ident(sn) if sn else None)
        payload = (
            {"uid": config["uid"], "modelSearchType": 2}
            if source == "inventory"
            else {"wifiSN": sn, "page": page}
        )
        custom = headers["token"] != config["token"]
        try:
            async with self.limit:
                obj = await request(self.session, ROUTES[source], headers, body=payload)
        except Expired:
            if custom:
                raise Failure("override_auth") from None
            raise
        code = str(obj.get("code"))
        if code == "401" or re.search(
            r"token.{0,6}(过期|失效|expired)|登录已失效|请重新登录", str(obj.get("msg", "")), re.I
        ):
            if custom:
                raise Failure("override_auth")
            raise Expired("auth")
        if source == "warning" and (
            code == "403"
            or re.search(
                r"无权限|没有权限|权限不足|无权查看|未授权访问|permission denied|forbidden",
                str(obj.get("msg", "")),
                re.I,
            )
        ):
            raise Failure("denied")
        if code not in ("200", "0", "None") or obj.get("success") is False:
            raise Failure("rejected")
        data = obj.get("data")
        if source == "inventory":
            return devices(data)
        if source == "warning" and isinstance(data, dict):
            if str(data.get("wifiSN") or sn).strip() != sn:
                raise Failure("device_mismatch")
            if str(data.get("code")) == "403":
                raise Failure("denied")
            containers = [data[k] for k in ("list", "records") if isinstance(data.get(k), list)]
            if len(containers) == 1:
                data = containers[0]
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise Failure("schema")
        if any(str(r.get("wifiSN") or sn).strip() != sn for r in data):
            raise Failure("device_mismatch")
        return data


class SignIn:
    """A single interactive flow, including the server's optional challenge."""

    def __init__(self, inputs):
        self.user = inputs["account"].strip()
        self.secret = inputs["password"]
        self.country = inputs.get("add86", True)
        self.version = inputs.get("version", CLIENT)
        self.session_id = uuid.uuid4().hex.upper()
        self.jar = aiohttp.CookieJar()
        self.key = None

    def clear(self):
        self.secret = ""
        self.user = ""
        self.jar.clear()
        self.key = None

    def seal(self, raw):
        try:
            cipher = self.key.encrypt(raw.encode(), padding.PKCS1v15())
        except (ValueError, TypeError):
            raise Failure("auth") from None
        return base64.b64encode(cipher).decode()

    async def attempt(self, answer=None, ask_picture=False):
        common = {
            "ver": "20230913",
            "lang": "zh_CN",
            "reqSource": "app",
            "uniqueCode": str(uuid.UUID(self.session_id)).upper(),
            "clientAPPVersion": self.version,
            "User-Agent": UA,
            "terminalName": "iPhone",
            "terminalModel": "iPhone",
            "phoneName": "iPhone",
            "clientOSVersion": "0.0",
            "kds-debug": "1",
            "Accept-Language": "zh-Hans-CN;q=1, en-CN;q=0.9, zh-Hant-CN;q=0.8",
        }
        phone = self.user
        if self.country and re.fullmatch(r"1[0-9]{10}", phone):
            phone = "86" + phone
        async with aiohttp.ClientSession(cookie_jar=self.jar, trust_env=False) as session:
            if self.key is None:
                raw = await request(session, "user/login/rsa/publicKey", common)
                try:
                    key = serialization.load_der_public_key(
                        base64.b64decode(raw["data"], validate=True)
                    )
                    if not isinstance(key, rsa.RSAPublicKey):
                        raise ValueError
                    self.key = key
                except (ValueError, KeyError, TypeError):
                    raise Failure("schema") from None
            if not ask_picture:
                user = self.user if answer is None else phone
                challenge = await request(
                    session, "user/nonce", common, query={"username": self.seal(user)}
                )
                nonce = challenge.get("data")
                if not nonce or not isinstance(nonce, str):
                    raise Failure("auth")
                now = int(time.time() * 1000)
                encrypted = self.seal(compact(dict(pwd=self.secret, n=nonce, t=now)))
                if answer is None:
                    method = "getuserbytel"
                    form = dict(tel=self.seal(user), encrypt=1, password=encrypted)
                else:
                    method = "abnormal"
                    form = dict(
                        password=encrypted, code=answer.strip(), name=self.seal(user), encrypt=1
                    )
                reply = await request(
                    session, "user/login/" + method, common | {"timestamp": str(now)}, body=form
                )
                auth = reply.get("data")
                if (
                    str(reply.get("code")) == "200"
                    and isinstance(auth, dict)
                    and auth.get("token")
                    and auth.get("uid")
                ):
                    self.clear()
                    return dict(
                        token=str(auth["token"]), uid=str(auth["uid"]), agent=UA, phone="iPhone"
                    )
                if not re.search(
                    "验证码|图形码|图形验证|安全验证|异常验证|captcha|verify code",
                    str(reply.get("msg", "")),
                    re.I,
                ):
                    raise Failure("auth")
            return await request(
                session,
                "user/login/graphicalCode",
                {"User-Agent": "KaadasLock/7", "Accept-Language": "zh-CN,zh-Hans;q=0.9"},
                body={"name": phone},
                picture=True,
            )
