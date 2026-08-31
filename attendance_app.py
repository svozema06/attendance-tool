import streamlit as st
import pandas as pd
import re
from collections import Counter
import io
import difflib

# 1. 页面全局基础配置
st.set_page_config(page_title="考勤表自动汇总系统", page_icon="📊", layout="wide")

# 2. 注入自定义 CSS 美化界面，底部正中固定开发者署名
st.markdown("""
<style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    
    .block-container {
        padding-top: 2.5rem;
        padding-bottom: 100px; /* 给底部署名留出空间 */
    }

    /* 居中固定在底部的开发者信息 */
    .developer-footer {
        position: fixed;
        bottom: 20px;
        left: 50%;
        transform: translateX(-50%);
        text-align: center;
        font-size: 13px;
        color: #9CA3AF;
        font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif;
        line-height: 1.6;
        z-index: 100;
        background-color: rgba(255, 255, 255, 0.9);
        padding: 8px 16px;
        border-radius: 8px;
        box-shadow: 0 2px 10px rgba(0,0,0,0.05);
    }
</style>
""", unsafe_allow_html=True)

st.title("📊 考勤表自动汇总系统")
st.markdown("<p style='color:#6B7280; margin-bottom:1rem;'>支持中方单模块及中澳混合考勤数据的一键清洗、核对与结构化输出。</p>", unsafe_allow_html=True)

# 3. 基础信息区域：使用带有下拉箭头的折叠面板
with st.expander("汇总前基本信息", expanded=True):
    col_a, col_b = st.columns(2)
    with col_a:
        week_input = st.text_input("📍 当前周次", placeholder="例如：第十周")
    with col_b:
        grade_input = st.text_input("🎓 所属年级", placeholder="例如：24级")
    
    st.markdown("<br>", unsafe_allow_html=True)
    # index=None 让它默认不勾选任何项，强制用户主动选择
    mode = st.radio(
        "请选择考勤表情况：",
        ("情况一：需汇总考勤表均是中方考勤", "情况二：需汇总考勤表是中方+澳方考勤"),
        index=None, 
        help="系统将根据所选情况，自动切换缺勤与旷课的折算规则。"
    )

# 4. 主页面区域：数据上传
st.subheader("📁 考勤数据上传区")

# 将命名要求明文高亮显示
st.info("⚠️ **必须遵守的命名要求**：上传的考勤表命名需均为 `xx日国教xx专业xx班xx课`（系统将自动从中提取缺勤日期）。")
attendance_files = st.file_uploader("📥 上传原始考勤表 (可多选，必填项)", accept_multiple_files=True, type=['xlsx', 'xls'])

st.markdown("<br>", unsafe_allow_html=True)

# 辅助上传区
st.markdown("##### 📎 辅助核对名单 (必填)")
col1, col2 = st.columns(2)
with col1:
    st.info("💡 **学生会任职匹配**：上传后将在汇总表中自动挂载所属部门。")
    su_file = st.file_uploader("上传最新学生会名单", type=['xlsx', 'xls'])
with col2:
    st.info("💡 **班级花名册核对**：上传后将自动纠错日常考勤表中的错别字。")
    roster_file = st.file_uploader("上传该级所有班级名单", type=['xlsx', 'xls'])

st.divider()

# 5. 核心处理逻辑区
if st.button("🚀 开始清洗并生成汇总表", type="primary", use_container_width=True):
    # 增加前置拦截逻辑，任何一项没填都不往下执行
    if not mode:
        st.error("⚠️ 请先在「汇总前基本信息」中选择考勤表情况！", icon="🚨")
        st.stop()
    if not week_input or not grade_input:
        st.error("⚠️ 请在「汇总前基本信息」中填写完整的「周次」和「年级」！", icon="🚨")
        st.stop()
    if not attendance_files:
        st.error("⚠️ 尚未检测到考勤表，请在考勤数据上传区上传至少一份文件！", icon="🚨")
        st.stop()
    if not su_file or not roster_file:
        st.error("⚠️ 辅助核对名单（学生会名单、班级名单）目前均为必填项，请上传完整！", icon="🚨")
        st.stop()

    with st.spinner("系统正在进行数据清洗与交叉核对，请稍候..."):
        # 解析花名册，建立正确姓名库
        valid_names = {}
        try:
            roster_df = pd.read_excel(roster_file)
            name_col = [c for c in roster_df.columns if '名' in c][0]
            class_col = [c for c in roster_df.columns if '班' in c][0]
            for _, row in roster_df.dropna(subset=[name_col]).iterrows():
                valid_names[str(row[name_col]).strip()] = str(row[class_col]).strip()
        except Exception as e:
            st.error(f"解析班级名单出错，请确保表头包含'姓名'和'班级'列: {e}")
                
        # 解析学生会名单，建立精准的 姓名-部门 映射
        su_dict = {}
        try:
            su_df = pd.read_excel(su_file)
            name_col = [c for c in su_df.columns if '名' in c][0]
            dept_col = [c for c in su_df.columns if '部' in c][0]
            for _, row in su_df.dropna(subset=[name_col, dept_col]).iterrows():
                su_dict[str(row[name_col]).strip()] = str(row[dept_col]).strip()
        except Exception as e:
            st.error(f"解析学生会名单出错，请确保表头包含'姓名'和'部门'列: {e}")

        summary_data = {}
        
        # 姓名纠错匹配函数
        def get_correct_name(raw_name):
            raw_name = str(raw_name).strip()
            if not valid_names:
                return raw_name
            if raw_name in valid_names:
                return raw_name
            matches = difflib.get_close_matches(raw_name, valid_names.keys(), n=1, cutoff=0.7)
            return matches[0] if matches else raw_name

        for file in attendance_files:
            filename = file.name
            date_match = re.search(r'(\d{1,2}\.\d{1,2})', filename)
            file_date = date_match.group(1) if date_match else "未知日期"
            
            try:
                df = pd.read_excel(file)
            except Exception as e:
                st.error(f"读取文件 {filename} 失败: {e}")
                continue
                
            df = df.dropna(how='all')

            is_aus = ('签到状态' in df.columns or '签到' in "".join(df.columns)) and "情况二" in mode
            
            name_cols = [c for c in df.columns if '名' in c]
            if not name_cols:
                continue
            name_col = name_cols[0]
            
            for _, row in df.dropna(subset=[name_col]).iterrows():
                raw_name = row[name_col]
                name = get_correct_name(raw_name)
                
                if name not in summary_data:
                    summary_data[name] = {
                        "班级": valid_names.get(name, ""),
                        "累计次数": 0,
                        "累计课时": 0,
                        "缺勤日期": set(),
                        "旷课日期": set(),
                        "课程列表": [],
                        "部门": su_dict.get(name, "")
                    }
                
                record = summary_data[name]
                
                if is_aus:
                    status = str(row.get('签到状态', '')).strip()
                    course = str(row.get('课程名称', '未知课程')).strip()
                    if '缺勤' in status:
                        record["累计次数"] += 2
                        record["累计课时"] += 4
                        record["缺勤日期"].add(file_date)
                        record["课程列表"].append(course)
                    elif '旷课' in status:
                        record["累计次数"] += 1
                        record["累计课时"] += 2
                        record["旷课日期"].add(file_date)
                        record["课程列表"].append(course)
                else:
                    course_cols = [c for c in df.columns if '课程' in c]
                    course = str(row[course_cols[0]]).strip() if course_cols else "未知课程"
                    
                    times = int(row.get('旷课次数', 1)) if '旷课次数' in df.columns and pd.notna(row['旷课次数']) else 1
                    hours = int(row.get('旷课课时', 2)) if '旷课课时' in df.columns and pd.notna(row['旷课课时']) else 2
                    
                    record["累计次数"] += times
                    record["累计课时"] += hours
                    record["旷课日期"].add(file_date)
                    record["课程列表"].append(course)
                    
                    if not record["班级"]:
                        class_cols = [c for c in df.columns if '班' in c]
                        if class_cols:
                            record["班级"] = str(row[class_cols[0]]).strip()

        final_list = []
        idx = 1
        for name, data in summary_data.items():
            if data["累计次数"] == 0:
                continue
            
            course_counts = Counter(data["课程列表"])
            course_strs = [f"{c}*{count}" if count > 1 else c for c, count in course_counts.items()]
            course_display = "\n".join(course_strs)
            
            final_list.append({
                "序号": idx,
                "姓名": name,
                "班级": data["班级"],
                "累计次数": data["累计次数"],
                "累计课时": data["累计课时"],
                "缺勤日期": "、".join(sorted(list(data["缺勤日期"]))),
                "旷课日期": "、".join(sorted(list(data["旷课日期"]))),
                "课程": course_display,
                "部门": data["部门"]
            })
            idx += 1
            
        if not final_list:
            st.info("☑️ 所上传的考勤表中未检测到缺勤或旷课数据。")
            st.stop()

        final_df = pd.DataFrame(final_list)
        st.success("✅ 数据处理完毕！最终汇总表已生成如下：")
        st.dataframe(final_df, use_container_width=True)
        
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            final_df.to_excel(writer, index=False, sheet_name='汇总表')
            workbook = writer.book
            worksheet = writer.sheets['汇总表']
            wrap_format = workbook.add_format({'text_wrap': True, 'align': 'center', 'valign': 'vcenter'})
            header_format = workbook.add_format({'bold': True, 'bg_color': '#E2E8F0', 'align': 'center', 'border': 1, 'font_color': '#1E293B'})
            
            for col_num, value in enumerate(final_df.columns.values):
                worksheet.write(0, col_num, value, header_format)
                
            worksheet.set_column('A:A', 8, wrap_format)
            worksheet.set_column('B:C', 15, wrap_format)
            worksheet.set_column('D:E', 12, wrap_format)
            worksheet.set_column('F:G', 18, wrap_format)
            worksheet.set_column('H:H', 30, wrap_format)
            worksheet.set_column('I:I', 15, wrap_format)
            
        output.seek(0)
        
        out_filename = f"{week_input}{grade_input}考勤汇总表.xlsx"
        
        st.markdown("<br>", unsafe_allow_html=True)
        st.download_button(
            label="⬇️ 导出 Excel 格式汇总表",
            data=output,
            file_name=out_filename,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary"
        )

# 6. 渲染底部正中开发者署名
st.markdown(
    """
    <div class="developer-footer">
        开发者：马硕泽<br>
        若有任何bug请联系马硕泽进行修复
    </div>
    """,
    unsafe_allow_html=True
)
