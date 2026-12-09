# cet6-site

英语六级真题练习站：Node 服务 + 静态前端 + 题库 JSON。

- 服务端：`server.js`（零依赖 http 服务，端口见文件内常量）
- 前端：`public/index.html`、`app.js`、`style.css`、`translate.js`、`account.js`
- 数据：`public/data/*.json`（题目与解析）
- 工具：`tools/*.py`（题库解析与清洗脚本）

## 运行

```bash
node server.js
```

浏览器打开 `http://127.0.0.1:<port>`。

## 关于听力音频

`public/audio/` 下 1331 个 mp3（约 244 MB）未入库，原因是个体体积与总量超出仓库合理范围。
自行准备音频时按 `public/data` 中的文件名对应放入 `public/audio/`，目录结构与原站一致。

> 密钥、Cookie 与会话令牌在入库前已剔除或替换为 `<REDACTED>`。
