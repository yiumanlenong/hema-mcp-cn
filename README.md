# hema-mcp-cn（盒马大陆版只读 MCP，非官方）

让 AI 助手通过 MCP（模型上下文协议，Model Context Protocol）只读查询
盒马（中国大陆版）的门店、分类、已知商品详情。

**如实说明**：搜索已解锁（2026-12-21 真实账号验证）：走微信小程序网关
`acs.m.shyhhema.com` 的 `mtop.wdk.search.item.applet`，需导入
小程序请求头到 `~/.hema-cn/mini_headers.json`（0600，抓包获得）；
无请求头匿名仍被风控 `RGV587_ERROR`。匿名可通的是门店名录、门店信息、分类树、
已知商品详情。

只读设计：不下单、不加购、不领券、不改地址/收藏；不实现登录，
不处理滑块/验证码，出现时请你本人处理。

## 原理说明

盒马官网只是品牌宣传页，没有商品搜索/登录/订单入口，购物全引导到
App/微信小程序，网页端 cookie 导出这条路不成立。

盒马微信小程序走阿里 mtop（移动淘宝开放平台）网关：

- 网关 `https://acs.m.taobao.com/h5/<api>/1.0/`，appKey（应用标识）`12574478`
- 签名 `sign = md5(token & t & appKey & data)`，token 取首响应下发的
  `_m_h5_tk` cookie（匿名握手即可，无需登录）
- 门店名录是官方静态文件
  `hema-infra-center.oss-cn-zhangjiakou.aliyuncs.com/lnc/store.json`

## 工具

| 工具 | 说明 | 匿名实测 |
|---|---|---|
| `auth_status` | 当前模式（匿名/已导入 cookie）与门控状态 | ✅ |
| `list_stores` | 门店名录，可按城市/区县/业态过滤 | ✅ |
| `shop_info` | 数字 shopId → 门店全名/业态/坐标 | ✅ |
| `categories` | 门店一级分类树 | ✅ |
| `get_product` | 商品详情：标题/卖点/常规价/规格/产地等属性 | ✅ |
| `search_products` | 关键词搜索（小程序网关，需导入请求头） | ✅ 已验证 |
| `new_products` | 新品/上新（等价关键词搜索） | ✅ 已验证 |

价格按门店走：`get_product`/`search_products` 必须传数字 `shop_id`
（或设环境变量 `HEMA_SHOP_ID`）。门店名录里的 `code` 是组织编码，
**不是**数字 shopId，拿它查分类会被接口拒绝。数字 shopId 目前只能
从小程序抓包或商品分享链接里获得（见下文）。

## 安装与启动

需要 Python 3.10+，零依赖（只用标准库），手写 stdio（标准输入输出）
JSON-RPC 实现 MCP 的 initialize / tools/list / tools/call。

```bash
git clone https://github.com/yiumanlenong/hema-mcp-cn.git
cd hema-mcp-cn
python3 bin/hema_mcp.py
```

在支持 MCP 的客户端里把 `python3 /path/to/hema-mcp-cn/bin/hema_mcp.py`
配置为 server 启动命令即可。

可选环境变量：`HEMA_SHOP_ID`（默认数字门店 ID）、
`HEMA_GEO`（默认经纬度，`经度,纬度`，门店级即可，不要填精确住址）、
`HEMA_GATEWAY`（网关，默认 `https://acs.m.taobao.com`）。

## 登录态导入（可选，未经真实账号验证）

搜索/新品/分类下商品列表/会员价/库存都需登录态。若你能提供
小程序/App 抓包得到的 cookie，可导入后让 `search_products`
带登录态重试：

```bash
python3 bin/import_cookie.py < cookie.txt
# cookie.txt 内容为 "a=b; c=d" 字符串，或 {"cookies": {"a": "b"}} JSON
```

写入 `~/.hema-cn/cookies.json`（权限 0600），工具只读入内存、
永不回显值。

抓包获取 cookie/shopId 的步骤（你本人操作，工具不代劳）：

1. 电脑装抓包工具（如 Charles/mitmproxy），手机 Wi-Fi 代理指向电脑，
   手机装并信任抓包根证书（iOS 还需在「证书信任设置」里开启）。
2. 打开盒马微信小程序，选好配送门店，搜一个商品。
3. 在抓包记录里找 `acs.m.taobao.com` 的 `mtop.wdk.search.item` 请求：
   其请求头 Cookie 即要导入的 cookie；请求参数 `data` 里的
   `shopIds` 即数字 shopId。
4. 把 Cookie 字符串存文件喂给上面的 `import_cookie.py`；
   shopId 设为环境变量 `HEMA_SHOP_ID` 或每次调用时传。

注意：小程序可能有证书钉扎（pinning，固定证书防抓包），
抓不到时不要硬闯。

## 说明与限制（如实标注）

- 未实测：导入登录态后搜索是否可通、cookie 有效期多久、
  与手机端是否互踢。若仍返回 `RGV587_ERROR`，说明还缺风控参数，
  不要循环重试。
- 会员价匿名恒为 0、库存状态匿名不可靠，结果里已标注，
  不要据此下结论。
- 订单查询未实现。
- 凭证文件（`~/.hema-cn/cookies.json`）等同于登录态，
  不要提交到任何仓库、不要外发。
- 请控制请求频率，仅用于查询公开商品信息。

## 许可证

MIT。非盒马官方产品，与盒马/阿里巴巴无关联；
接口为公开前端资源逆向，可能随官方改版失效。
