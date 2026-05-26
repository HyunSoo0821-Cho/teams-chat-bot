import os
import re
from langchain_community.document_loaders import TextLoader, PyPDFLoader
from langchain_core.documents import Document

def _parse_category_title(source: str):
    """'[인사제도] 포상휴가.md' -> ('인사제도', '포상휴가'). 대괄호 없으면 ('기타', 파일명)"""
    name = os.path.splitext(os.path.basename(source))[0]
    m = re.match(r"^\[(.+?)\]\s*(.+)$", name)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "기타", name

def load_and_merge_data(base_dir="data"):
    """
    지정된 디렉토리를 탐색하여 마크다운 파일(.md)과 
    동일 폴더 내의 첨부파일(.pdf)을 하나로 병합하여 반환합니다.
    """
    documents = []
    for root, dirs, files in os.walk(base_dir):
        md_files = [f for f in files if f.endswith('.md')]
        pdf_files = [f for f in files if f.endswith('.pdf')]

        for md_file in md_files:
            md_path = os.path.join(root, md_file)
            try:
                md_loader = TextLoader(md_path, encoding="utf-8")
                md_docs = md_loader.load()
                merged_content = md_docs[0].page_content if md_docs else ""
            except Exception as e:
                print(f"[{md_file}] 로드 실패: {e}")
                continue

            # 동일 폴더에 PDF가 있다면 내용을 추출하여 마크다운 본문 끝에 병합
            for pdf_file in pdf_files:
                pdf_path = os.path.join(root, pdf_file)
                try:
                    pdf_loader = PyPDFLoader(pdf_path)
                    pdf_docs = pdf_loader.load()
                    pdf_content = "\n".join([doc.page_content for doc in pdf_docs])
                    merged_content += f"\n\n[첨부파일 내용: {pdf_file}]\n{pdf_content}"
                except Exception as e:
                    print(f"[{pdf_file}] 첨부파일 로드 실패: {e}")

            # 병합된 내용을 바탕으로 새로운 Document 객체 생성
            if merged_content:
                category, title = _parse_category_title(md_file)
                documents.append(
                    Document(
                        page_content=merged_content, 
                        metadata={"source": md_path, 
                                  "folder": root, 
                                  "category": category, 
                                  "title": title}
                    )
                )
                
    return documents