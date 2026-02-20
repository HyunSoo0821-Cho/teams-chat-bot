import os
import re
from urllib.parse import unquote
from langchain_community.document_loaders import UnstructuredMarkdownLoader
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

# 1. 설정
DATA_DIR = "./data" 

def load_notion_export(file_path):
    """
    Markdown 파일을 읽고, 같은 폴더의 PDF 파일들을 찾아 텍스트를 추출하여 병합합니다.
    """
    # 1. 메인 Markdown 파일 로드
    loader = UnstructuredMarkdownLoader(file_path)
    documents = loader.load()

    if not documents:
        return []

    main_doc = documents[0] # Markdown 본문
    content = main_doc.page_content
    base_path = os.path.dirname(file_path)

    # 2. 같은 폴더의 모든 PDF 파일 찾기
    attached_text = ""
    try:
        files_in_dir = os.listdir(base_path)
        pdf_files = [f for f in files_in_dir if f.endswith('.pdf')]
        
        if pdf_files:
            print(f"발견된 PDF 파일: {pdf_files}")
        
        for pdf_file in pdf_files:
            full_pdf_path = os.path.join(base_path, pdf_file)
            print(f"  └─ PDF 발견 및 병합 중: {pdf_file}")
            try:
                pdf_loader = PyPDFLoader(full_pdf_path)
                pdf_docs = pdf_loader.load()
                # PDF 페이지들의 텍스트를 하나로 합침
                pdf_text = "\n".join([page.page_content for page in pdf_docs])
                attached_text += f"\n\n[첨부파일 내용: {pdf_file}]\n{pdf_text}"
            except Exception as e:
                print(f"  경고: PDF 로드 실패: {e}")
    except Exception as e:
        print(f"  경고: 폴더 읽기 실패: {e}")
    
    # 3. 본문 + 첨부파일 내용 합치기
    main_doc.page_content = content + attached_text
    return main_doc

def get_chunked_documents():
    """
    폴더 내 문서를 읽고 청킹된 데이터를 반환하는 함수
    """
    # 1. 파일 목록 가져오기
    md_files = []
    for root, dirs, files in os.walk(DATA_DIR):
        for file in files:
            if file.endswith(".md"):
                md_files.append(os.path.join(root, file))

    print(f"총 {len(md_files)}개의 Markdown 문서를 발견했습니다.")

    # 2. 문서 로드 및 병합
    all_docs = []
    for md_file in md_files:
        print(f"처리 중: {md_file}")
        merged_doc = load_notion_export(md_file)
        if merged_doc is not None:
            all_docs.append(merged_doc)
        else:
            print(f"건너뜀: {md_file} (내용 없음 또는 오류)")

    # 3. 청킹
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    chunked_docs = text_splitter.split_documents(all_docs)
    
    print(f"\n--- 처리 완료 ---")
    print(f"청킹된 조각 개수: {len(chunked_docs)}")
    
    return chunked_docs

# 이 파일만 단독으로 실행할 때만 동작하도록 설정, docs 앞부분 출력
if __name__ == "__main__":
    docs = get_chunked_documents()
    if docs:
        print(docs[0].page_content[:200])