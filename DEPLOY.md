# 部署说明（Streamlit Community Cloud）

本项目是一个标准 Streamlit 应用，入口文件 `app.py`，依赖已在 `requirements.txt` 中固定版本，不依赖任何本地环境变量即可启动（不填模型密钥也能使用示例报告与本地规则引擎）。

## 一、准备仓库

1. 在 GitHub 新建一个仓库，名字建议 `youju-editorial-check`，**可见性选 Public**（免费版 Streamlit Cloud 只支持公开仓库）。
2. 把本目录全部文件推上去。已排除 `.venv/`、`__pycache__/` 与任何密钥文件，见 `.gitignore`。
3. 确认仓库根目录能看到 `app.py` 和 `requirements.txt`。

## 二、在 Streamlit Cloud 创建应用

1. 打开 <https://share.streamlit.io>，用 GitHub 账号登录并授权。
2. 点 **New app** → **Deploy a public app from GitHub**。
3. 依次填写：
   - Repository：`你的账号/youju-editorial-check`
   - Branch：`main`
   - Main file path：`app.py`
4. 点 **Deploy**，等待 2–4 分钟构建完成。

## 三、自定义子域名

部署成功后进入应用设置（App settings → General → App URL），把随机生成的子域名改成好记的，例如 `youju-editorial-check`，最终地址形如：

```text
https://youju-editorial-check.streamlit.app
```

无查询参数、无口令，可直接填入作品介绍书的演示链接栏。

## 四、运行时的两个已知行为

1. **闲置休眠**：免费实例在一段时间无访问后会休眠，首次打开需要 20–40 秒唤醒，页面会显示唤醒提示。评审期间建议提前打开一次预热。
2. **访问速度**：境内访问 `*.streamlit.app` 可通，但不如国内节点稳定。若评审侧网络受限，可同时保留一份国内部署的镜像地址作为备用。

## 五、可选：让访客现场调用模型

默认不配置任何密钥，访客看到的是示例报告与本地规则引擎，不会产生任何调用费用。若希望访客能现场运行语义核对，让其在页面侧栏自行填写自己的 API Base URL、模型 ID 与 Key 即可，服务端不保存任何凭据。

如确需服务端统一提供密钥，在 Streamlit Cloud 的 **App settings → Secrets** 中填入：

```toml
YOUJU_API_BASE_URL = "https://api.deepseek.com/v1"
YOUJU_API_KEY = "sk-..."
YOUJU_MODEL = "deepseek-chat"
```

⚠️ 不要把 `secrets.toml` 提交进仓库；该文件已在 `.gitignore` 中排除。
