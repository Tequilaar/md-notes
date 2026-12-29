# CodeMirror 6 离线编辑器

仅在打开正文编辑器时加载 cm.min.js。它是一个自包含的浏览器 ES 模块。运行和安装只用仓库内的成品，不访问包仓库。

源码来自 [CodeMirror](https://codemirror.net/) 在 npm 官方仓库发布的包。直接使用 view 6.44.5、state 6.7.6、commands 6.11.2、lang-markdown 6.5.3。入口见 entry.txt。所有包的精确版本、下载地址与完整性摘要见 package-lock.json。LICENSE 逐一保留打入成品的 MIT 授权与版权声明。esbuild 0.25.12 只在维护者重建时使用。

从仓库根目录在临时目录复现。只有下载依赖这一步需要网络，也可用已填充的 npm 缓存加 --offline。

```sh
src="$PWD/static/codemirror"
work="$(mktemp -d)"
cp "$src"/package*.json "$work/"
cp "$src/entry.txt" "$work/entry.js"
cd "$work"
npm ci --ignore-scripts --no-audit --no-fund
./node_modules/.bin/esbuild entry.js --bundle --format=esm --minify --target=safari15,chrome100 --legal-comments=none --metafile=meta.json --outfile=cm.min.js
cmp cm.min.js "$src/cm.min.js"
```

升级时按 meta.json 中 inputs 所属的包去重，核对许可证并同步替换 LICENSE。不要复制 node_modules 进项目。

成品 SHA-256 为 `f2638b3c35394a6717a29888053a0472d4a15d2a5ade30debe6c33863ff46f51`。
