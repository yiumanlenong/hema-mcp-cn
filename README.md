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
| `auth_status` | 当前模式（匿名/已导入小程序请求头）与门控状态 | ✅ |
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

## 小程序请求头导入与失效处理（搜索/新品必需）

搜索和新品走微信小程序网关，必须带小程序请求头，否则返回风控
`RGV587_ERROR`。请求头存 `~/.hema-cn/mini_headers.json`（权限 0600，
工具只读入内存、永不回显值），需要的字段：
`sgcookie`、`bx-umidtoken`、`bx-ua`、`openId`、`unionId`、
`wx-deviceId`、`wx-installId`、`wx-sessionId`、`mini-janus`、
`x-tap`、`x-ticid`、`x-smallstc`、`x-i18n-language`、
`Accept`、`Referer`、`User-Agent`、`content-type`。

获取步骤（你本人操作，工具不代劳）：

1. 手机装抓包工具（如 Stream），装并信任其 CA 证书
   （iOS 还需在「证书信任设置」里开启完全信任）。
2. 开始抓包，打开盒马微信小程序，选好配送门店，搜一个商品
   （如「牛奶」），等结果出来后停抓包。
3. 过滤 `search`，导出那几条请求的 HAR 文件；导不到搜索请求时，
   任意一条 `acs.m.shyhhema.com` 请求（如日志上报）也可以，
   请求头是同一套（2026-12-23 实测）。
4. 从 HAR 里任一条盒马请求的请求头提取上列字段，写成 JSON 存到
   `~/.hema-cn/mini_headers.json` 并设权限 0600；搜索请求参数
   `data` 里的 `storeIds` 即数字 shopId，设为环境变量
   `HEMA_SHOP_ID` 或每次调用时传。
5. 提取完删除 HAR 原文件——它含完整登录凭证，不要外发、不要入库。

**请求头会过期，而且很快**（三次实测）：

- 2026-12-21 抓的请求头用了约 2 天，12-23 上午开始返回
  `RGV587_ERROR`；
- 2026-12-23 下午重抓，12-24 正常，12-25 起连续 4 天风控；
- 2026-12-28 下午重抓，12-29 正常，12-30 又风控。

后两次有效期只有约 1 天多。重抓更新后立即恢复，但意味着
搜索/新品需要几乎每天手动重抓一次才能保持可用，
**不适合无人值守的定时任务**（如每日新品推送），
方案可用性不太好，这一点请先知悉。
搜索突然被风控时，先按此重抓，不要循环重试；
重抓后仍失败，才是接口改版或出口被风控。
盒马 App 路线已实测走不通：App 搜索流量不走系统代理抓不到
（2026-12-21、12-28 两次验证），匿名调 App 网关同样被风控。


## 说明与限制（如实标注）

- 请求头有效期约 1 天多（三轮实测，见上文），总是过期，
  需频繁手动重抓，不适合无人值守定时任务，可用性不太好；
  与手机端是否互踢未验证。若返回 `RGV587_ERROR`，
  先按上文重抓请求头，不要循环重试。
- 会员价匿名恒为 0、库存状态匿名不可靠，结果里已标注，
  不要据此下结论。
- 订单查询未实现。
- 凭证文件（`~/.hema-cn/mini_headers.json` 等）等同于登录态，
  不要提交到任何仓库、不要外发。
- 请控制请求频率，仅用于查询公开商品信息。

## 许可证

MIT。非盒马官方产品，与盒马/阿里巴巴无关联；
接口为公开前端资源逆向，可能随官方改版失效。
