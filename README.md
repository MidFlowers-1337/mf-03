# 邻里跳蚤市场 🎪

小区邻居之间买卖 / 交换闲置物品的小站。Python + Litestar + SQLite，前端纯原生 HTML/CSS/JS，无框架。

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

> 仅需要 `litestar[standard]` 和 `python-multipart` 两个包。

### 2. 启动

```bash
python app.py
```

启动后打开浏览器访问：

```
http://localhost:8000
```

第一次启动会自动创建 `market.db`（SQLite 数据库）和 `uploads/`（图片上传目录），并内置 3 个测试账号：

| 用户名 | 昵称 | 密码 |
|--------|------|------|
| zhang_san | 张三 | 123456 |
| li_si | 李四 | 123456 |
| wang_wu | 王五 | 123456 |

也可以在注册页自己建新号。

## 功能一览

- **居民登录 / 注册**：密码存哈希，会话走 Cookie
- **发布闲置**：标题、描述、分类、成色、出售价 / 换物需求，最多 5 张图
- **搜索**：按关键词（模糊匹配标题/描述/换物需求）、分类、成色筛选
- **详情页**：图片轮播、卖家信息、一键收藏、私信、下单
- **私信**：支持站内对话，能关联具体物品
- **收藏夹**：一眼找到感兴趣的闲置
- **下单**：两种方式——直接购买 or 以物换物
- **交易状态机**（状态流转硬编码校验，不能乱跳）：
  ```
  pending_confirm（待确认）
     ├─→ confirmed（已确认, 待交接）
     │      ├─→ completed（已完成）
     │      └─→ cancelled（取消）
     └─→ cancelled（取消）
  ```
  - 卖家：确认交易、标记完成 / 取消（仅待确认时）
  - 买家：待确认可取消；确认后仍可取消；完成后双方互评
- **互评**：5 星打分 + 文字评论，交易完成才能评，同交易每人一次
- **数据一致性**：物品状态会随交易自动更新（available → reserved → sold），取消会在无其它进行中交易时恢复可交易

## 约束 / 选型说明

| 要求 | 实现 |
|------|------|
| 后端框架 | Litestar 2.x |
| 数据库 | SQLite，直接写 SQL，无 ORM |
| 搜索 | SQLite LIKE 模糊匹配，未用 ES |
| 交易状态校验 | 单独模块 `transaction_fsm.py` 统管 |
| 前端 | 原生 HTML/CSS/JS，零框架 |
| 部署 | 单进程 `python app.py`，8000 端口，不用 docker |

## 跑测试

### 1. 交易状态机单元测试（不启动服务）

```bash
python -m tests.test_transactions
```

覆盖所有合法 / 非法流转路径、终态不可变、回退被拦截。

### 2. 端到端完整业务验证

```bash
python verify.py
```

脚本会：
1. 启动 `python app.py` 后台
2. 注册两个新用户
3. 卖家发带图闲置
4. 买家关键词搜索命中 → 收藏 → 私信 → 下单
5. 卖家确认 → 卖家完成
6. 双方互评
7. 买卖双方分别查同一条交易，对比字段一致（对账）
8. 校验非法流转 / 重复下单被拦截
9. 打印通过 / 失败统计并退出

任何一步失败会直接终止并打印失败点，便于定位。

## 目录结构

```
mf-03/
├── app.py                  # Litestar 入口 + 所有 API 路由
├── database.py             # SQLite 连接 + 建表 + 种子数据
├── transaction_fsm.py      # 交易状态机（流转校验单独放这）
├── verify.py               # 端到端验证脚本
├── requirements.txt
├── README.md
├── tests/
│   ├── __init__.py
│   └── test_transactions.py  # 状态机单元测试
├── static/
│   ├── index.html
│   ├── style.css
│   └── app.js              # 原生 JS 单页（路由 / 渲染 / 交互）
├── uploads/                # 图片上传目录（首次启动自动创建）
└── market.db               # SQLite 数据库（首次启动自动创建）
```

## 小技巧

- 首次发闲置建议用 `zhang_san` / `li_si` 互相对测，一个发一个买，几步就能走完交易全流程
- 想重置数据：关掉 `python app.py`，删掉 `market.db` 和 `uploads/` 下的文件，重开即可
