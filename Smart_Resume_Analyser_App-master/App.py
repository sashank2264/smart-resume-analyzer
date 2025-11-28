

import streamlit as st
import nltk
import spacy
nltk.download('stopwords')
# Ensure the spaCy model is available on the host. This will raise if model missing.
spacy.load('en_core_web_sm')

import pandas as pd
import base64
import time
import datetime
from pyresparser import ResumeParser
from pdfminer3.layout import LAParams, LTTextBox
from pdfminer3.pdfpage import PDFPage
from pdfminer3.pdfinterp import PDFResourceManager
from pdfminer3.pdfinterp import PDFPageInterpreter
from pdfminer3.converter import TextConverter
import io
from streamlit_tags import st_tags
from PIL import Image
import pymysql
import pymysql.cursors
from Courses import ds_course, web_course, android_course, ios_course, uiux_course, resume_videos, interview_videos
import pafy
import plotly.express as px
import youtube_dl
import random
import yt_dlp


# def fetch_yt_video(link):
#     video = pafy.new(link)
#     return video.title


# replace pafy usage with yt_dlp for robust metadata extraction


def fetch_yt_video(link):
    """
    Return the video title for a YouTube link using yt_dlp.
    Falls back to pafy if yt_dlp is not available (rare).
    """
    try:
        ydl_opts = {
            'quiet': True,
            'skip_download': True,
            # minimal extractors to avoid extra output
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(link, download=False)
            # common keys: 'title', 'uploader', 'webpage_url'
            title = info.get('title') or info.get('fulltitle') or None
            return title
    except Exception as e:
        # Last-resort fallback to pafy if installed
        try:
            import pafy
            video = pafy.new(link)
            return video.title
        except Exception:
            # return None or a placeholder if both fail
            return None


def get_table_download_link(df, filename, text):
    csv = df.to_csv(index=False)
    b64 = base64.b64encode(csv.encode()).decode()
    href = f'<a href="data:file/csv;base64,{b64}" download="{filename}">{text}</a>'
    return href


def pdf_reader(file):
    resource_manager = PDFResourceManager()
    fake_file_handle = io.StringIO()
    converter = TextConverter(resource_manager, fake_file_handle, laparams=LAParams())
    page_interpreter = PDFPageInterpreter(resource_manager, converter)
    with open(file, 'rb') as fh:
        for page in PDFPage.get_pages(fh, caching=True, check_extractable=True):
            page_interpreter.process_page(page)
        text = fake_file_handle.getvalue()

    converter.close()
    fake_file_handle.close()
    return text


def show_pdf(file_path):
    with open(file_path, "rb") as f:
        base64_pdf = base64.b64encode(f.read()).decode('utf-8')
    pdf_display = F'<iframe src="data:application/pdf;base64,{base64_pdf}" width="700" height="1000" type="application/pdf"></iframe>'
    st.markdown(pdf_display, unsafe_allow_html=True)


def course_recommender(course_list):
    st.subheader("**Courses & Certificates🎓 Recommendations**")
    c = 0
    rec_course = []
    no_of_reco = st.slider('Choose Number of Course Recommendations:', 1, 10, 4)
    random.shuffle(course_list)
    for c_name, c_link in course_list:
        c += 1
        st.markdown(f"({c}) [{c_name}]({c_link})")
        rec_course.append(c_name)
        if c == no_of_reco:
            break
    return rec_course


# ---------------------------
# DB connection - using utf8mb4 and DictCursor to make introspection easier
# ---------------------------
connection = pymysql.connect(
    host='localhost',
    user='root',
    password='Safari@41721',
    charset='utf8mb4',
    cursorclass=pymysql.cursors.DictCursor,
    autocommit=False
)
cursor = connection.cursor()


def ensure_db_and_table():
    """
    Create database SRA and table user_data if not exists.
    If table exists with VARCHAR columns for skills/courses, modify to TEXT.
    """
    # Create DB if not exists
    cursor.execute("CREATE DATABASE IF NOT EXISTS SRA CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
    connection.select_db("SRA")

    DB_table_name = 'user_data'
    # Create table with TEXT fields for skill/ course columns (safe default)
    table_sql = f"""
    CREATE TABLE IF NOT EXISTS {DB_table_name} (
         ID INT NOT NULL AUTO_INCREMENT,
         Name VARCHAR(100),
         Email_ID VARCHAR(100),
         resume_score VARCHAR(8),
         Timestamp VARCHAR(50),
         Page_no VARCHAR(5),
         Predicted_Field VARCHAR(100),
         User_level VARCHAR(50),
         Actual_skills TEXT,
         Recommended_skills TEXT,
         Recommended_courses TEXT,
         PRIMARY KEY (ID)
    ) CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
    """
    cursor.execute(table_sql)

    # If table existed previously with varchar columns, alter them to TEXT.
    cols_to_fix = {
        'Actual_skills': 'TEXT',
        'Recommended_skills': 'TEXT',
        'Recommended_courses': 'TEXT'
    }

    for col, target_type in cols_to_fix.items():
        cursor.execute(
            """
            SELECT DATA_TYPE
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s
            """, (DB_table_name, col)
        )
        row = cursor.fetchone()
        if row:
            dtype = row.get('DATA_TYPE', '').lower()
            # If it's varchar/char or anything other than text/json/longtext, alter it
            if dtype in ('varchar', 'char'):
                alter_sql = f"ALTER TABLE {DB_table_name} MODIFY COLUMN {col} {target_type} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
                cursor.execute(alter_sql)
    connection.commit()


def insert_data(name, email, res_score, timestamp, no_of_pages, reco_field, cand_level, skills, recommended_skills,
                courses):
    DB_table_name = 'user_data'
    insert_sql = f"INSERT INTO {DB_table_name} (Name, Email_ID, resume_score, Timestamp, Page_no, Predicted_Field, User_level, Actual_skills, Recommended_skills, Recommended_courses) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
    rec_values = (
        name,
        email,
        str(res_score),
        timestamp,
        str(no_of_pages),
        reco_field,
        cand_level,
        skills,
        recommended_skills,
        courses
    )
    cursor.execute(insert_sql, rec_values)
    connection.commit()


# Streamlit page config
st.set_page_config(page_title="Smart Resume Analyzer", page_icon='./Logo/SRA_Logo.ico')


def run():
    st.title("Smart Resume Analyser")
    st.sidebar.markdown("# Choose User")
    activities = ["Normal User", "Admin"]
    choice = st.sidebar.selectbox("Choose among the given options:", activities)

    # logo
    img = Image.open('./Logo/SRA_Logo.jpg')
    img = img.resize((250, 250))
    st.image(img)

    # Ensure DB/table ready (and migrate existing VARCHAR -> TEXT if needed)
    ensure_db_and_table()

    if choice == 'Normal User':
        pdf_file = st.file_uploader("Choose your Resume", type=["pdf"])
        if pdf_file is not None:
            save_image_path = './Uploaded_Resumes/' + pdf_file.name
            with open(save_image_path, "wb") as f:
                f.write(pdf_file.getbuffer())
            show_pdf(save_image_path)

            # Parse resume
            resume_data = ResumeParser(save_image_path).get_extracted_data()
            if resume_data:
                resume_text = pdf_reader(save_image_path)

                st.header("**Resume Analysis**")
                st.success("Hello " + (resume_data.get('name') or 'User'))
                st.subheader("**Your Basic info**")
                try:
                    st.text('Name: ' + str(resume_data.get('name', '')))
                    st.text('Email: ' + str(resume_data.get('email', '')))
                    st.text('Contact: ' + str(resume_data.get('mobile_number', '')))
                    st.text('Resume pages: ' + str(resume_data.get('no_of_pages', '')))
                except Exception:
                    pass

                cand_level = ''
                pages = resume_data.get('no_of_pages') or 0
                try:
                    pages = int(pages)
                except Exception:
                    pass

                if pages == 1:
                    cand_level = "Fresher"
                    st.markdown("<h4 style='text-align: left; color: #d73b5c;'>You are looking Fresher.</h4>",
                                unsafe_allow_html=True)
                elif pages == 2:
                    cand_level = "Intermediate"
                    st.markdown("<h4 style='text-align: left; color: #1ed760;'>You are at intermediate level!</h4>",
                                unsafe_allow_html=True)
                elif pages >= 3:
                    cand_level = "Experienced"
                    st.markdown("<h4 style='text-align: left; color: #fba171;'>You are at experience level!</h4>",
                                unsafe_allow_html=True)

                st.subheader("**Skills Recommendation💡**")
                keywords = st_tags(label='### Skills that you have',
                                   text='See our skills recommendation',
                                   value=resume_data.get('skills', []), key='1')

                # keywords sets
                ds_keyword = ['tensorflow', 'keras', 'pytorch', 'machine learning', 'deep learning', 'flask',
                              'streamlit']
                web_keyword = ['react', 'django', 'node js', 'react js', 'php', 'laravel', 'magento', 'wordpress',
                               'javascript', 'angular js', 'c#', 'flask']
                android_keyword = ['android', 'android development', 'flutter', 'kotlin', 'xml', 'kivy']
                ios_keyword = ['ios', 'ios development', 'swift', 'cocoa', 'cocoa touch', 'xcode']
                uiux_keyword = ['ux', 'adobe xd', 'figma', 'zeplin', 'balsamiq', 'ui', 'prototyping', 'wireframes',
                                'storyframes', 'adobe photoshop', 'photoshop', 'editing', 'adobe illustrator',
                                'illustrator', 'adobe after effects', 'after effects', 'adobe premier pro',
                                'premier pro', 'adobe indesign', 'indesign', 'wireframe', 'solid', 'grasp',
                                'user research', 'user experience']

                recommended_skills = []
                reco_field = ''
                rec_course = []

                for i in resume_data.get('skills', []):
                    if not i:
                        continue
                    token = i.lower()
                    if token in ds_keyword:
                        reco_field = 'Data Science'
                        st.success("** Our analysis says you are looking for Data Science Jobs.**")
                        recommended_skills = ['Data Visualization', 'Predictive Analysis', 'Statistical Modeling',
                                              'Data Mining', 'Clustering & Classification', 'Data Analytics',
                                              'Quantitative Analysis', 'Web Scraping', 'ML Algorithms', 'Keras',
                                              'Pytorch', 'Probability', 'Scikit-learn', 'Tensorflow', "Flask",
                                              'Streamlit']
                        st_tags(label='### Recommended skills for you.', text='Recommended skills generated from System',
                                value=recommended_skills, key='2')
                        st.markdown(
                            "<h4 style='text-align: left; color: #1ed760;'>Adding these skills to resume will boost🚀 the chances of getting a Job💼</h4>",
                            unsafe_allow_html=True)
                        rec_course = course_recommender(ds_course)
                        break
                    elif token in web_keyword:
                        reco_field = 'Web Development'
                        st.success("** Our analysis says you are looking for Web Development Jobs **")
                        recommended_skills = ['React', 'Django', 'Node JS', 'React JS', 'php', 'laravel', 'Magento',
                                              'wordpress', 'Javascript', 'Angular JS', 'c#', 'Flask', 'SDK']
                        st_tags(label='### Recommended skills for you.', text='Recommended skills generated from System',
                                value=recommended_skills, key='3')
                        st.markdown(
                            "<h4 style='text-align: left; color: #1ed760;'>Adding these skills to resume will boost🚀 the chances of getting a Job💼</h4>",
                            unsafe_allow_html=True)
                        rec_course = course_recommender(web_course)
                        break
                    elif token in android_keyword:
                        reco_field = 'Android Development'
                        st.success("** Our analysis says you are looking for Android App Development Jobs **")
                        recommended_skills = ['Android', 'Android development', 'Flutter', 'Kotlin', 'XML', 'Java',
                                              'Kivy', 'GIT', 'SDK', 'SQLite']
                        st_tags(label='### Recommended skills for you.', text='Recommended skills generated from System',
                                value=recommended_skills, key='4')
                        st.markdown(
                            "<h4 style='text-align: left; color: #1ed760;'>Adding these skills to resume will boost🚀 the chances of getting a Job💼</h4>",
                            unsafe_allow_html=True)
                        rec_course = course_recommender(android_course)
                        break
                    elif token in ios_keyword:
                        reco_field = 'IOS Development'
                        st.success("** Our analysis says you are looking for IOS App Development Jobs **")
                        recommended_skills = ['IOS', 'IOS Development', 'Swift', 'Cocoa', 'Cocoa Touch', 'Xcode',
                                              'Objective-C', 'SQLite', 'Plist', 'StoreKit', "UI-Kit", 'AV Foundation',
                                              'Auto-Layout']
                        st_tags(label='### Recommended skills for you.', text='Recommended skills generated from System',
                                value=recommended_skills, key='5')
                        st.markdown(
                            "<h4 style='text-align: left; color: #1ed760;'>Adding these skills to resume will boost🚀 the chances of getting a Job💼</h4>",
                            unsafe_allow_html=True)
                        rec_course = course_recommender(ios_course)
                        break
                    elif token in uiux_keyword:
                        reco_field = 'UI-UX Development'
                        st.success("** Our analysis says you are looking for UI-UX Development Jobs **")
                        recommended_skills = ['UI', 'User Experience', 'Adobe XD', 'Figma', 'Zeplin', 'Balsamiq',
                                              'Prototyping', 'Wireframes', 'Storyframes', 'Adobe Photoshop', 'Editing',
                                              'Illustrator', 'After Effects', 'Premier Pro', 'Indesign', 'Wireframe',
                                              'Solid', 'Grasp', 'User Research']
                        st_tags(label='### Recommended skills for you.', text='Recommended skills generated from System',
                                value=recommended_skills, key='6')
                        st.markdown(
                            "<h4 style='text-align: left; color: #1ed760;'>Adding these skills to resume will boost🚀 the chances of getting a Job💼</h4>",
                            unsafe_allow_html=True)
                        rec_course = course_recommender(uiux_course)
                        break

                # Insert into table
                ts = time.time()
                cur_date = datetime.datetime.fromtimestamp(ts).strftime('%Y-%m-%d')
                cur_time = datetime.datetime.fromtimestamp(ts).strftime('%H:%M:%S')
                timestamp = str(cur_date + '_' + cur_time)

                st.subheader("**Resume Tips & Ideas💡**")
                resume_score = 0
                if 'Objective' in resume_text:
                    resume_score += 20
                    st.markdown("<h4 style='text-align: left; color: #1ed760;'>[+] Awesome! You have added Objective</h4>",
                                unsafe_allow_html=True)
                else:
                    st.markdown(
                        "<h4 style='text-align: left; color: #fabc10;'>[-] According to our recommendation please add your career objective, it will give your career intention to the Recruiters.</h4>",
                        unsafe_allow_html=True)

                if 'Declaration' in resume_text:
                    resume_score += 20
                    st.markdown("<h4 style='text-align: left; color: #1ed760;'>[+] Awesome! You have added Declaration✍</h4>",
                                unsafe_allow_html=True)
                else:
                    st.markdown(
                        "<h4 style='text-align: left; color: #fabc10;'>[-] According to our recommendation please add Declaration✍. It will give the assurance that everything written on your resume is true and fully acknowledged by you</h4>",
                        unsafe_allow_html=True)

                # (the original hobbies check had a logical bug; fixed to check substring properly)
                if ('Hobbies' in resume_text) or ('Interests' in resume_text):
                    resume_score += 20
                    st.markdown("<h4 style='text-align: left; color: #1ed760;'>[+] Awesome! You have added your Hobbies⚽</h4>",
                                unsafe_allow_html=True)
                else:
                    st.markdown("<h4 style='text-align: left; color: #fabc10;'>[-] According to our recommendation please add Hobbies⚽. It will show your personality to the Recruiters and give the assurance that you are fit for this role or not.</h4>",
                                unsafe_allow_html=True)

                if 'Achievements' in resume_text:
                    resume_score += 20
                    st.markdown("<h4 style='text-align: left; color: #1ed760;'>[+] Awesome! You have added your Achievements🏅 </h4>",
                                unsafe_allow_html=True)
                else:
                    st.markdown("<h4 style='text-align: left; color: #fabc10;'>[-] According to our recommendation please add Achievements🏅. It will show that you are capable for the required position.</h4>",
                                unsafe_allow_html=True)

                if 'Projects' in resume_text:
                    resume_score += 20
                    st.markdown("<h4 style='text-align: left; color: #1ed760;'>[+] Awesome! You have added your Projects👨‍💻 </h4>",
                                unsafe_allow_html=True)
                else:
                    st.markdown("<h4 style='text-align: left; color: #fabc10;'>[-] According to our recommendation please add Projects👨‍💻. It will show that you have done work related the required position or not.</h4>",
                                unsafe_allow_html=True)

                st.subheader("**Resume Score📝**")
                st.markdown(
                    """
                    <style>
                        .stProgress > div > div > div > div {
                            background-color: #d73b5c;
                        }
                    </style>""",
                    unsafe_allow_html=True,
                )
                my_bar = st.progress(0)
                score = 0
                for percent_complete in range(resume_score):
                    score += 1
                    time.sleep(0.1)
                    my_bar.progress(percent_complete + 1)
                st.success('** Your Resume Writing Score: ' + str(score) + '**')
                st.warning("** Note: This score is calculated based on the content that you have added in your Resume. **")
                st.balloons()

                # Prepare values to insert (skills fields as strings)
                skills_str = str(resume_data.get('skills', ''))
                recommended_skills_str = str(recommended_skills)
                rec_course_str = str(rec_course)

                insert_data(resume_data.get('name'), resume_data.get('email'), str(resume_score), timestamp,
                            str(resume_data.get('no_of_pages')), reco_field, cand_level, skills_str,
                            recommended_skills_str, rec_course_str)

                # Bonus videos
                st.header("**Bonus Video for Resume Writing Tips💡**")
                resume_vid = random.choice(resume_videos)
                res_vid_title = fetch_yt_video(resume_vid)
                st.subheader("✅ **" + res_vid_title + "**")
                st.video(resume_vid)

                st.header("**Bonus Video for Interview👨‍💼 Tips💡**")
                interview_vid = random.choice(interview_videos)
                int_vid_title = fetch_yt_video(interview_vid)
                st.subheader("✅ **" + int_vid_title + "**")
                st.video(interview_vid)

            else:
                st.error('Something went wrong..')

    else:
        # Admin Side
        st.success('Welcome to Admin Side')
        ad_user = st.text_input("Username")
        ad_password = st.text_input("Password", type='password')
        if st.button('Login'):
            if ad_user == 'sashank' and ad_password == 'Sashank@41721':
                st.success("Welcome Sashank")
                cursor.execute('SELECT * FROM user_data')
                data = cursor.fetchall()
                st.header("**User's👨‍💻 Data**")
                df = pd.DataFrame(data, columns=['ID', 'Name', 'Email', 'Resume Score', 'Timestamp', 'Total Page',
                                                 'Predicted Field', 'User Level', 'Actual Skills', 'Recommended Skills',
                                                 'Recommended Course'])
                st.dataframe(df)
                st.markdown(get_table_download_link(df, 'User_Data.csv', 'Download Report'), unsafe_allow_html=True)

                plot_data = pd.read_sql('SELECT * FROM user_data;', connection)

                labels = plot_data.Predicted_Field.unique()
                values = plot_data.Predicted_Field.value_counts()
                st.subheader("📈 **Pie-Chart for Predicted Field Recommendations**")
                fig = px.pie(df, values=values, names=labels, title='Predicted Field according to the Skills')
                st.plotly_chart(fig)

                labels = plot_data.User_level.unique()
                values = plot_data.User_level.value_counts()
                st.subheader("📈 ** Pie-Chart for User's👨‍💻 Experienced Level**")
                fig = px.pie(df, values=values, names=labels, title="Pie-Chart📈 for User's👨‍💻 Experienced Level")
                st.plotly_chart(fig)
            else:
                st.error("Wrong ID & Password Provided")


run()
