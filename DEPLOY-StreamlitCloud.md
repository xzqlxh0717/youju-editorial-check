# 部署到 Streamlit Community Cloud（免费，域名不含任何工具名）

部署完成后你的链接形如 `https://<你起的名字>.streamlit.app`——干净、无参数、无口令，评委直接点开。

## 你需要准备

- 一个 GitHub 账号（免费）
- 一个 Streamlit 账号（免费，用 GitHub 登录即可）

## 三步

### 1. 把本目录传成一个 GitHub 仓库

本目录已经是可直接上传的干净副本（无虚拟环境、无缓存、无密钥）。网页操作即可：

1. GitHub 右上角 **New repository** → 名字建议 `youju-editor` → 选 **Public** → 不要勾 README / .gitignore → Create。
2. 在新仓库页点 **uploading an existing file**，把本目录**里面的所有文件与文件夹**拖进去（包含 `.streamlit`、`data`、`examples`、`tests`），Commit。

> 用命令行也行：`git init && git add . && git commit -m "init" && git branch -M main && git remote add origin <仓库地址> && git push -u origin main`

### 2. 在 Streamlit Cloud 建应用

1. 打开 <https://share.streamlit.io> → 用 GitHub 登录 → **Create app**。
2. 选你的仓库、分支 `main`、主文件路径填 `app.py`。
3. 展开 **Advanced settings**，Python 版本选 **3.11**。
4. 点 **Deploy**。首次构建大约 2–4 分钟。

### 3. 起一个好看的子域名

应用建好后进入 **Settings → General → Custom subdomain**，把随机串改成语义化的名字（例如 `youju-editor`），链接就固定为
`https://youju-editor.streamlit.app`。

## 评委打开后看到什么

- 不需要密钥：点侧栏「载入智能体示例报告」即可看到一次真实运行的六步轨迹、引文校验通过率与词元用量。
- 想现场跑模型：在侧栏「模型服务设置」填自己的 API Key，费用由他自己承担。
- 页面已隐藏 Streamlit 默认菜单与页脚，观感接近独立产品。

## 两个必须知道的代价

1. **冷启动**：免费实例闲置一段时间会睡眠，评委首次打开可能等 20–40 秒（页面会显示唤醒提示）。如果评审期集中访问，建议提前十分钟打开一次唤醒。
2. **境内访问**：`streamlit.app` 在国内通常可访问但速度不稳定，个别网络环境会慢。若赛事评委主要在国内且网络受限，**继续用带口令的链接反而更稳**——它由国内节点承载。

## 私有仓库的情况

仓库若设为 Private，云端应用仍可正常部署（Streamlit 会请求仓库读取权限），但**源码不对评委公开**。本项目的价值之一是可复核，建议 Public。
