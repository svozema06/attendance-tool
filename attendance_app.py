
import streamlit as st
import pandas as pd
import re
from collections import Counter
import io
import difflib

st.set_page_config(page_title="考勤表汇总工具", layout="wide")

st.title("考勤表汇总工具")
st.caption("支持中方考勤与中澳混合考勤数据的一键清洗与汇总")

# 1. 基础信息填写
st.markdown("### 1. 基础信息")
col1, col2 = st.columns(2)
with col1:
    week_input = st.text_input("请输入周次", placeholder="例如：第十周")
with col2:
    grade_input = st.text_input("请输入年级", placeholder="例如：24级")

# 2. 模式选择
st.markdown("### 2. 汇总模式")
mode = st.radio(
    "请选择考勤表情况",
    ("情况一：需汇总考勤表均是中方考勤", "情况二：需汇总考勤表是中方+澳方考勤")
)

# 3. 文件上传区
st.markdown("### 3. 数据上传")
attendance_files = st.file_uploader("上传考勤表 (可多选，命名需均为'xx日国教xx专业xx班xx课')", accept_multiple_files=True, type=['xlsx', 'xls'])

col3, col4 = st.columns(2)
with col3:
    su_file = st.file_uploader("在此处上传学生会相关人员最新名单", type=['xlsx', 'xls'], help="用于自动匹配学生会部门。名单中需包含'姓名'和'部门'列")
with col4:
    roster_file = st.file_uploader("在此处上传该级所有班级名单", type=['xlsx', 'xls'], help="用于核对名字书写是否有错误。名单中需包含'姓名'和'班级'列")

# 核心处理逻辑
if st.button("开始汇总", type="primary"):
    if not attendance_files:
        st.warning("请上传至少一份考勤表！")
        st.stop()
    if not week_input or not grade_input:
        st.warning("请填写周次和年级！")
        st.stop()

    # 解析花名册，建立正确姓名库
    valid_names = {}
    if roster_file:
        try:
            roster_df = pd.read_excel(roster_file)
            name_col = [c for c in roster_df.columns if '名' in c][0]
            class_col = [c for c in roster_df.columns if '班' in c][0]
            # 严格剔除姓名为空的行，防止漏掉或误读有效数据
            for _, row in roster_df.dropna(subset=[name_col]).iterrows():
                valid_names[str(row[name_col]).strip()] = str(row[class_col]).strip()
        except Exception as e:
            st.error(f"解析班级名单出错，请确保表头包含'姓名'和'班级'列: {e}")
            
    # 解析学生会名单，建立精准的 姓名-部门 映射
    su_dict = {}
    if su_file:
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
        # 允许一定程度的容错匹配
        matches = difflib.get_close_matches(raw_name, valid_names.keys(), n=1, cutoff=0.7)
        return matches[0] if matches else raw_name

    for file in attendance_files:
        filename = file.name
        # 提取日期 (例如: 5.28)
        date_match = re.search(r'(\d{1,2}\.\d{1,2})', filename)
        file_date = date_match.group(1) if date_match else "未知日期"
        
        try:
            df = pd.read_excel(file)
        except Exception as e:
            st.error(f"读取文件 {filename} 失败: {e}")
            continue
            
        df = df.dropna(how='all')

        # 动态判定表格类型：如果包含“签到状态”且选择了情况二，则按澳方逻辑处理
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
                    "部门": su_dict.get(name, "") # 严格按照上传字典映射
                }
            
            record = summary_data[name]
            
            if is_aus:
                # 【澳方逻辑】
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
                # 【中方逻辑】均记作旷课，2课时1次
                course_cols = [c for c in df.columns if '课程' in c]
                course = str(row[course_cols[0]]).strip() if course_cols else "未知课程"
                
                # 尝试从原表中读取次数和课时，若没有则默认 1次 2课时
                times = int(row.get('旷课次数', 1)) if '旷课次数' in df.columns and pd.notna(row['旷课次数']) else 1
                hours = int(row.get('旷课课时', 2)) if '旷课课时' in df.columns and pd.notna(row['旷课课时']) else 2
                
                record["累计次数"] += times
                record["累计课时"] += hours
                record["旷课日期"].add(file_date)
                record["课程列表"].append(course)
                
                # 若花名册未上传，尝试从当前表格补全班级信息
                if not record["班级"]:
                    class_cols = [c for c in df.columns if '班' in c]
                    if class_cols:
                        record["班级"] = str(row[class_cols[0]]).strip()

    # 数据格式化为最终表
    final_list = []
    idx = 1
    for name, data in summary_data.items():
        if data["累计次数"] == 0:
            continue
        
        # 课程排重统计 (转为 课程*n 格式)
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
        st.info("所上传的考勤表中未检测到缺勤/旷课数据。")
        st.stop()

    final_df = pd.DataFrame(final_list)
    st.success("汇总完成！请预览：")
    st.dataframe(final_df)
    
    # 导出到内存以便下载
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        final_df.to_excel(writer, index=False, sheet_name='汇总表')
        # 样式美化
        workbook = writer.book
        worksheet = writer.sheets['汇总表']
        wrap_format = workbook.add_format({'text_wrap': True, 'align': 'center', 'valign': 'vcenter'})
        header_format = workbook.add_format({'bold': True, 'bg_color': '#D9E1F2', 'align': 'center', 'border': 1})
        
        # 应用表头样式
        for col_num, value in enumerate(final_df.columns.values):
            worksheet.write(0, col_num, value, header_format)
            
        # 调整列宽
        worksheet.set_column('A:A', 8, wrap_format)
        worksheet.set_column('B:C', 15, wrap_format)
        worksheet.set_column('D:E', 12, wrap_format)
        worksheet.set_column('F:G', 18, wrap_format)
        worksheet.set_column('H:H', 30, wrap_format)
        worksheet.set_column('I:I', 15, wrap_format)
        
    output.seek(0)
    
    out_filename = f"{week_input}{grade_input}考勤汇总表.xlsx"
    st.download_button(
        label="📥 下载最终汇总表 (Excel)",
        data=output,
        file_name=out_filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
