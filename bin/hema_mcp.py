#!/usr/bin/env python3
"""盒马（大陆版）只读 MCP（模型上下文协议）服务器，零依赖手写 stdio JSON-RPC。

已实测（2026-12-21，匿名）：
- 门店名录（官方 OSS 静态文件）、门店详情、分类树、商品详情可匿名调用。
- 商品搜索 mtop.wdk.search.item 匿名被风控拦截（RGV587_ERROR），
  三个网关（acs.m.taobao.com / acs-m.freshippo.com / h5api.m.taobao.com）一致。
  若用户导入登录态 cookie（~/.hema-cn/cookies.json，0600），搜索会带上它重试；
  该路径未经真实账号验证，工具结果会如实标注。
- 新品频道无已知的匿名接口；new_products 只做等价尝试并如实返回门控状态，
  不编造新品数据。

只读边界：不下单、不加购、不领券、不改地址/收藏。唯一非只读是匿名握手
拿 _m_h5_tk cookie（签名用），不涉及账号。
凭证不写进代码/日志；cookie 文件只读入内存、永不回显。
"""
from __future__ import annotations

import hashlib
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

GATEWAY = os.environ.get("HEMA_GATEWAY", "https://acs.m.taobao.com")
APPKEY = "12574478"  # 盒马微信小程序 appKey（应用标识，公开逆向资料）
STORE_JSON = "https://hema-infra-center.oss-cn-zhangjiakou.aliyuncs.com/lnc/store.json"
COOKIE_FILE = os.path.expanduser("~/.hema-cn/cookies.json")
MINI_GATEWAY = "https://acs.m.shyhhema.com"  # 微信小程序网关（2026-12-21 抓包实测）
MINI_HEADERS_FILE = os.path.expanduser("~/.hema-cn/mini_headers.json")
MINI_TTID = "wap_SG_HMHS_H5@hswxhmxs_iPhone_8.10.5"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
      "AppleWebKit/605.1.15 Mobile/15E148 MicroMessenger/8.0")
DEFAULT_SHOP = os.environ.get("HEMA_SHOP_ID", "")
DEFAULT_GEO = os.environ.get("HEMA_GEO", "")  # "经度,纬度"，门店级即可，勿填精确住址


class HemaError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self.login_cookie_loaded = self._load_login_cookies()
        self._stores = None

    def _load_login_cookies(self) -> bool:
        """若用户导入过登录态 cookie 则载入；只记布尔，不回显值。"""
        try:
            with open(COOKIE_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return False
        cookies = data.get("cookies") if isinstance(data, dict) else None
        if not isinstance(cookies, dict) or not cookies:
            return False
        for name, value in cookies.items():
            if not isinstance(value, str) or not value:
                continue
            c = http.cookiejar.Cookie(
                version=0, name=str(name), value=value, port=None,
                port_specified=False, domain=".taobao.com",
                domain_specified=True, domain_initial_dot=True, path="/",
                path_specified=True, secure=True, expires=None, discard=True,
                comment=None, comment_url=None, rest={}, rfc2109=False)
            self.jar.set_cookie(c)
        return True

    def _token(self) -> str:
        for c in self.jar:
            if c.name == "_m_h5_tk":
                return c.value.split("_", 1)[0]
        return ""

    def mtop(self, api: str, data: dict, ver: str = "1.0") -> dict:
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        last: dict = {}
        for _ in range(3):  # 首发拿 _m_h5_tk，刷新后重试
            t = str(int(time.time() * 1000))
            sign = hashlib.md5(
                f"{self._token()}&{t}&{APPKEY}&{body}".encode()).hexdigest()
            q = urllib.parse.urlencode({
                "jsv": "2.4.12", "appKey": APPKEY, "t": t, "sign": sign,
                "api": api, "v": ver, "type": "originaljson",
                "dataType": "json"})
            req = urllib.request.Request(
                f"{GATEWAY}/h5/{api}/{ver}/?{q}",
                data=("data=" + urllib.parse.quote(body)).encode(),
                headers={"User-Agent": UA,
                         "Referer": "https://servicewechat.com/",
                         "Content-Type": "application/x-www-form-urlencoded"})
            try:
                with self.opener.open(req, timeout=20) as r:
                    raw, status = r.read().decode("utf-8", "replace"), r.status
            except urllib.error.HTTPError as e:
                raw, status = e.read().decode("utf-8", "replace"), e.code
            except OSError as e:
                raise HemaError("NETWORK", f"请求 {api} 网络失败：{e}") from e
            try:
                last = json.loads(raw)
            except ValueError:
                raise HemaError(f"NON_JSON_HTTP_{status}",
                                f"{api} 返回非 JSON（HTTP {status}）") from None
            ret = (last.get("ret") or [""])[0]
            if "TOKEN" in ret.upper():
                continue
            return last
        return last

    @staticmethod
    def check(j: dict, api: str) -> dict:
        ret = (j.get("ret") or [""])[0]
        if "SUCCESS" in ret.upper():
            return j.get("data") or {}
        if "RGV587" in ret.upper():
            raise HemaError(
                "RGV587_ERROR",
                f"{api} 被盒马风控拦截（{ret}）。匿名搜索已实测必现；"
                "需要登录态 cookie 导入后重试（见 CONNECTOR.md），"
                "且导入后是否可通未经真实账号验证。")
        raise HemaError(ret.split("::")[0] or "UNKNOWN", f"{api} 返回：{ret}")

    # ---- 工具实现 ----
    def auth_status(self) -> dict:
        return {
            "mode": "login_cookie_imported" if self.login_cookie_loaded
                    else "anonymous",
            "login_cookie_file": COOKIE_FILE,
            "login_cookie_present": self.login_cookie_loaded,
            "anonymous_verified": ["list_stores", "shop_info", "categories",
                                   "get_product"],
            "gated_anonymous": ["search_products", "new_products"],
            "note": ("匿名可查门店/分类/商品详情；搜索与新品列表匿名被风控"
                     "（RGV587_ERROR，2026-12-21 实测）。导入登录态 cookie 后"
                     "搜索会带 cookie 重试，但未经真实账号验证，不保证可通。"),
            "default_shop_id": DEFAULT_SHOP or None,
            "default_geo_configured": bool(DEFAULT_GEO),
        }

    def list_stores(self, city: str = "", district: str = "",
                    format_name: str = "", limit: int = 50) -> dict:
        if self._stores is None:
            req = urllib.request.Request(STORE_JSON,
                                         headers={"User-Agent": UA})
            try:
                with self.opener.open(req, timeout=20) as r:
                    d = json.loads(r.read().decode("utf-8", "replace"))
            except (OSError, ValueError) as e:
                raise HemaError("STORE_JSON", f"门店名录拉取失败：{e}") from e
            self._stores = d.get("data") if isinstance(d, dict) else d
        out = []
        for s in self._stores or []:
            if city and city not in (s.get("city") or ""):
                continue
            if district and district not in (s.get("county") or ""):
                continue
            if format_name and format_name not in (
                    s.get("businessFormatName") or ""):
                continue
            out.append({
                "name": s.get("resourceName"), "code": s.get("orgResourceCode"),
                "format": s.get("businessFormatName"), "city": s.get("city"),
                "district": s.get("county"), "address": s.get("address"),
                "status": s.get("bizStatusName")})
            if len(out) >= max(1, min(int(limit), 200)):
                break
        return {"count_returned": len(out), "stores": out,
                "note": ("code 是组织编码，不是小程序数字 shopId；"
                         "数字 shopId 需从小程序抓包/分享链接获得，"
                         "名录里没有。")}

    def shop_info(self, shop_id: str) -> dict:
        api = "mtop.wdk.lbs.location.shopapi.getshopdatainfo.applets"
        d = self.check(self.mtop(api, {
            "shopId": str(shop_id), "shopIds": str(shop_id),
            "source": "wechat", "terminal": "hesuan_wx_applet"}), api)
        if not d.get("shopName"):
            raise HemaError("SHOP_NOT_FOUND",
                            f"shopId={shop_id} 无门店数据（可能不是数字 shopId）")
        return {"shopId": d.get("shopId"), "shopName": d.get("shopName"),
                "shortName": d.get("shortShopName"),
                "format": d.get("businessFormat"), "geoCode": d.get("geoCode"),
                "locationId": d.get("locationId")}

    def categories(self, shop_id: str, geo: str = "") -> dict:
        api = "mtop.wdk.classify.queryclassifypageV3.ext"
        d = self.check(self.mtop(api, {
            "shopIds": str(shop_id), "locationId": "",
            "lbsInfo": json.dumps({"geoCode": geo or DEFAULT_GEO}),
            "channelCode": "hm", "source": "wechat",
            "terminal": "hesuan_wx_applet"}), api)
        s = json.dumps(d, ensure_ascii=False)
        seen, out = set(), []
        for cid, title in re.findall(r'frontcatids=(\d+)&title=([^&"]+)', s):
            if cid not in seen:
                seen.add(cid)
                out.append({"catId": cid,
                            "name": urllib.parse.unquote(title)})
        return {"shopId": str(shop_id), "categories": out,
                "note": "分类下商品列表匿名拿不到（登录门控，已实测/现成项目一致）。"}

    def get_product(self, item_id: str, shop_id: str = "",
                    geo: str = "") -> dict:
        shop = str(shop_id or DEFAULT_SHOP)
        if not shop:
            raise HemaError("SHOP_ID_REQUIRED",
                            "需传 shop_id（数字门店 ID）或设环境变量 HEMA_SHOP_ID；"
                            "价格按门店走，不能无门店查价。")
        api = "mtop.wdk.detail.openservice"
        d = self.check(self.mtop(api, {
            "itemId": str(item_id), "shopIds": shop,
            "poi": geo or DEFAULT_GEO, "terminal": "HEMA_APPLETS"}), api)
        g = ((d.get("templateVO") or {}).get("global")) or {}
        if not g.get("itemName"):
            raise HemaError("ITEM_NOT_FOUND",
                            f"itemId={item_id} 在门店 {shop} 无详情数据")
        sku = (g.get("skuItemList") or [{}])[0]
        props = []
        nodes = g.get("appItemNodes") or {}
        for p in ((nodes.get("proertyListDataInfo") or {}).get("value") or {}
                  ).get("propList") or []:
            if p.get("propertyText"):
                props.append({"name": p["propertyText"],
                              "value": p.get("valueText")})
        chan = ((nodes.get("channelShopDataInfo") or {}).get("value") or {}
                ).get("channelShopInfo") or {}

        def yuan(fen):
            return round(fen / 100, 2) if isinstance(fen, (int, float)) else None

        return {
            "itemId": str(item_id), "title": g.get("itemName"),
            "subtitle": g.get("subTitle"),  # 卖点/亮点
            "price_yuan": yuan(g.get("discountPrice")),
            "origin_price_yuan": yuan(g.get("originPrice")),
            "member_price_yuan": yuan(sku.get("memberPrice")) or None,
            "spec": sku.get("saleSpec"), "unit": g.get("showUnit"),
            "properties": props, "image": g.get("mainImageUrl"),
            "shopId": shop, "shopName": chan.get("name"),
            "cityName": chan.get("cityName"),
            "stock_status_raw": g.get("itemStockStatus"),
            "note": ("常规价匿名可见；会员价匿名恒为 0（已实测）；"
                     "库存状态匿名不可靠（实测 -1/0），不要据此判断有无货。"),
        }

    def _mini_headers(self) -> dict:
        try:
            with open(MINI_HEADERS_FILE, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return {}
        if not isinstance(d, dict):
            return {}
        return {str(k): v for k, v in d.items() if isinstance(v, str)}

    def _handshake_token(self, shop: str) -> None:
        """先在淘宝网关匿名握手拿新鲜 _m_h5_tk，再复制到小程序网关域。

        实测（2026-12-21）：小程序网关不下发 _m_h5_tk，旧 cookie 的
        token 已过期判 FAIL_SYS_TOKEN_EMPTY；淘宝网关首发即下发新 token，
        带它调小程序搜索接口 SUCCESS。"""
        api = "mtop.wdk.lbs.location.shopapi.getshopdatainfo.applets"
        try:
            self.mtop(api, {"shopId": shop, "shopIds": shop,
                            "source": "wechat",
                            "terminal": "hesuan_wx_applet"})
        except HemaError:
            pass
        for c in list(self.jar):
            if c.name.startswith("_m_h5"):
                self.jar.set_cookie(http.cookiejar.Cookie(
                    0, c.name, c.value, None, False, ".shyhhema.com",
                    True, True, "/", True, True, None, True, None, None,
                    {}, False))

    def search_products(self, keyword: str, shop_id: str = "",
                        page: int = 1, page_size: int = 20,
                        geo: str = "", store_ids: str = "") -> dict:
        stores = str(store_ids or shop_id or DEFAULT_SHOP)
        if not stores:
            raise HemaError("SHOP_ID_REQUIRED",
                            "需传 shop_id/store_ids（数字门店 ID，逗号分隔）"
                            "或设 HEMA_SHOP_ID。")
        first_shop = stores.split(",")[0].strip()
        self._handshake_token(first_shop)
        api = "mtop.wdk.search.item.applet"
        data = {
            "keyword": keyword, "storeIds": stores, "order": "",
            "searchType": "mainSearch",
            "pageParam": json.dumps({"index": max(0, int(page) - 1),
                                     "pageSize": int(page_size)}),
            "extParam": json.dumps(
                {"scene_tag": "SG_WX_B2C_HESUAN_APPLETS",
                 "scenarioGroup": "HM"}),
            "clientType": "hema", "ttid": MINI_TTID,
            "channelSource": "wechat", "source": "wechat",
            "scenarioGroup": "HM", "terminal": "hesuan_wx_applet",
            "orderTerminal": "hesuan_wx_applet",
            "channelCode": "SG_WX_B2C_HESUAN_APPLETS"}
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        headers = {"User-Agent": UA, "Referer": "https://servicewechat.com/",
                   "Content-Type": "application/x-www-form-urlencoded"}
        mini = self._mini_headers()
        headers.update(mini)
        last = {}
        for _ in range(2):
            t = str(int(time.time() * 1000))
            sign = hashlib.md5(
                f"{self._token()}&{t}&{APPKEY}&{body}".encode()).hexdigest()
            q = urllib.parse.urlencode({
                "jsv": "2.4.12", "appKey": APPKEY, "t": t, "sign": sign,
                "api": api, "v": "1.0", "type": "originaljson",
                "ttid": MINI_TTID, "dataType": "json"})
            req = urllib.request.Request(
                f"{MINI_GATEWAY}/h5/{api}/1.0/?{q}",
                data=("data=" + urllib.parse.quote(body)).encode(),
                headers=headers)
            try:
                with self.opener.open(req, timeout=25) as r:
                    raw = r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                raw = e.read().decode("utf-8", "replace")
            except OSError as e:
                raise HemaError("NETWORK", f"搜索请求网络失败：{e}") from e
            try:
                last = json.loads(raw)
            except ValueError:
                raise HemaError("NON_JSON", "搜索接口返回非 JSON") from None
            ret = (last.get("ret") or [""])[0]
            if "TOKEN" in ret.upper():
                self._handshake_token(first_shop)
                continue
            break
        d = self.check(last, api)
        items = _extract_items(d)
        return {"keyword": keyword, "storeIds": stores,
                "mini_headers_used": bool(mini),
                "count_returned": len(items), "items": items,
                "note": ("微信小程序网关搜索（2026-12-21 真实账号验证）；"
                         "需 ~/.hema-cn/mini_headers.json 小程序请求头，"
                         "无此文件匿名会被风控。")}

    def new_products(self, shop_id: str = "", keyword: str = "新品",
                     page: int = 1, page_size: int = 20,
                     geo: str = "") -> dict:
        # 无已知匿名新品频道接口；以关键词搜索作等价尝试，如实暴露门控。
        try:
            r = self.search_products(keyword, shop_id, page, page_size, geo)
        except HemaError as e:
            raise HemaError(
                e.code,
                "新品列表匿名不可得：无已知匿名新品频道接口，"
                f"等价关键词搜索「{keyword}」同样被门控。{e.message}") from e
        r["note"] = ("以关键词搜索冒充上新查询，结果不等于官方新品频道排序；"
                     + r.get("note", ""))
        return r



def _extract_items(d: dict) -> list:
    """提取搜索商品（2026-12-21 实测结构：serviceTitle/price(分)/serviceId）。"""
    found = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("serviceTitle") and o.get("price") is not None:
                try:
                    yuan = round(int(o["price"]) / 100, 2)
                except (TypeError, ValueError):
                    yuan = None
                found.append({
                    "itemId": str(o.get("serviceId") or ""),
                    "title": o["serviceTitle"],
                    "subtitle": o.get("subTitle"),
                    "price_yuan": yuan,
                    "unit": o.get("priceUnit") or o.get("saleUnit"),
                    "shopId": o.get("shopId"),
                    "stock": o.get("stock"),
                    "image": o.get("mainImage")})
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(d)
    seen, out = set(), []
    for it in found:
        k = (it["itemId"], it["title"])
        if k not in seen:
            seen.add(k)
            out.append(it)
    return out


TOOLS = [
    {"name": "auth_status",
     "description": "查看当前模式（匿名/已导入登录 cookie）与各工具门控状态",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "list_stores",
     "description": "按城市/区县/业态查盒马门店名录（官方静态名录，匿名）",
     "inputSchema": {"type": "object", "properties": {
         "city": {"type": "string", "description": "如 深圳 / 东莞"},
         "district": {"type": "string", "description": "如 宝安区 / 虎门镇"},
         "format_name": {"type": "string", "description": "如 鲜生店 / 超盒算NB"},
         "limit": {"type": "integer", "default": 50}}}},
    {"name": "shop_info",
     "description": "按数字 shopId 查门店全名/业态/坐标（匿名）",
     "inputSchema": {"type": "object", "properties": {
         "shop_id": {"type": "string"}}, "required": ["shop_id"]}},
    {"name": "categories",
     "description": "查某门店一级分类树（匿名；分类下商品列表需登录）",
     "inputSchema": {"type": "object", "properties": {
         "shop_id": {"type": "string"},
         "geo": {"type": "string", "description": "经度,纬度（门店级）"}},
         "required": ["shop_id"]}},
    {"name": "get_product",
     "description": "按 itemId+shopId 查商品详情：标题/卖点/常规价/规格/属性（匿名）",
     "inputSchema": {"type": "object", "properties": {
         "item_id": {"type": "string"}, "shop_id": {"type": "string"},
         "geo": {"type": "string", "description": "经度,纬度（门店级）"}},
         "required": ["item_id"]}},
    {"name": "search_products",
     "description": "关键词搜索商品（微信小程序网关；需导入小程序请求头 mini_headers.json，2026-12-21 已验证）",
     "inputSchema": {"type": "object", "properties": {
         "keyword": {"type": "string"}, "shop_id": {"type": "string"},
         "page": {"type": "integer", "default": 1},
         "page_size": {"type": "integer", "default": 20},
         "geo": {"type": "string"}, "store_ids": {"type": "string", "description": "逗号分隔数字门店 ID 串"}},
         "required": ["keyword"]}},
    {"name": "new_products",
     "description": "新品/上新查询（无匿名新品接口；等价关键词搜索，匿名被门控，如实报错）",
     "inputSchema": {"type": "object", "properties": {
         "shop_id": {"type": "string"},
         "keyword": {"type": "string", "default": "新品"},
         "page": {"type": "integer", "default": 1},
         "page_size": {"type": "integer", "default": 20},
         "geo": {"type": "string"}}}},
]


def main() -> None:
    client = Client()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        method, rid = req.get("method"), req.get("id")
        if method == "initialize":
            result = {
                "protocolVersion": (req.get("params") or {}).get(
                    "protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "custom.hema", "version": "0.1.0"}}
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            p = req.get("params") or {}
            name, args = p.get("name"), p.get("arguments") or {}
            try:
                fn = getattr(client, name)
                data = fn(**args)
                result = {"content": [{"type": "text", "text": json.dumps(
                    data, ensure_ascii=False, indent=2)}], "isError": False}
            except HemaError as e:
                result = {"content": [{"type": "text", "text": json.dumps(
                    {"error_code": e.code, "error": e.message},
                    ensure_ascii=False, indent=2)}], "isError": True}
            except Exception as e:  # noqa: BLE001 - 如实回给调用方
                result = {"content": [{"type": "text", "text": json.dumps(
                    {"error_code": "INTERNAL", "error": str(e)},
                    ensure_ascii=False)}], "isError": True}
        elif method == "ping":
            result = {}
        else:
            if rid is not None:
                out.write(json.dumps({"jsonrpc": "2.0", "id": rid, "error": {
                    "code": -32601, "message": f"未知方法 {method}"}}) + "\n")
                out.flush()
            continue
        if rid is not None:
            out.write(json.dumps({"jsonrpc": "2.0", "id": rid,
                                  "result": result}, ensure_ascii=False) + "\n")
            out.flush()


if __name__ == "__main__":
    main()
