import os
from langchain_community.document_loaders import UnstructuredMarkdownLoader, PyPDFLoader
from langchain_core.documents import Document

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
                md_loader = UnstructuredMarkdownLoader(md_path)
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
                documents.append(
                    Document(
                        page_content=merged_content, 
                        metadata={"source": md_path, "folder": root}
                    )
                )
                
    return documents