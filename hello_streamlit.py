"""最小连通性探针：先在目标平台部署这一个文件，确认 Streamlit 能跑通。

Streamlit 不是普通的 HTTP 页面，它依赖一条常驻 WebSocket 连接推送界面。
很多"一键部署"平台只放行普通 HTTP，结果就是：页面骨架能打开，但一直转圈、
或者显示 "Connection error"。

判断方法：
1. 部署后打开链接，能看到这里的标题和按钮 → HTTP 通。
2. 点按钮后数字 +1 → WebSocket 通，Streamlit 可用，可以搬正式项目。
3. 一直转圈或报连接错误 → 该平台不支持 WebSocket，Streamlit 方案作废。

启动命令（平台要求填时）：streamlit run hello_streamlit.py --server.port $PORT --server.address 0.0.0.0
"""
import streamlit as st

st.title("连通性检查")
st.caption("看到按钮能加一，说明该平台支持 Streamlit 所需的 WebSocket 长连接。")

if "n" not in st.session_state:
    st.session_state.n = 0

if st.button("点我加一"):
    st.session_state.n += 1

st.metric("计数", st.session_state.n)
