"""
简历解析器
支持 PDF、Word、文本格式
"""

import io
from pathlib import Path
from typing import Union


class ResumeParser:
    """简历解析器，将各种格式转换为纯文本"""
    
    @staticmethod
    async def parse(file_path: Union[str, Path]) -> str:
        """
        解析简历文件为纯文本
        
        Args:
            file_path: 文件路径
        
        Returns:
            简历文本内容
        """
        file_path = Path(file_path)
        ext = file_path.suffix.lower()
        
        if ext == ".pdf":
            return ResumeParser._parse_pdf(file_path)
        elif ext in [".doc", ".docx"]:
            return ResumeParser._parse_word(file_path)
        elif ext == ".txt":
            return ResumeParser._parse_text(file_path)
        elif ext in [".md", ".markdown"]:
            return ResumeParser._parse_text(file_path)
        else:
            raise ValueError(f"不支持的文件格式: {ext}")
    
    @staticmethod
    async def parse_bytes(content: bytes, filename: str) -> str:
        """
        解析文件字节内容
        
        Args:
            content: 文件字节内容
            filename: 文件名（用于判断格式）
        
        Returns:
            简历文本内容
        """
        ext = Path(filename).suffix.lower()
        
        if ext == ".pdf":
            return ResumeParser._parse_pdf_bytes(content)
        elif ext in [".doc", ".docx"]:
            return ResumeParser._parse_word_bytes(content)
        elif ext in [".txt", ".md", ".markdown"]:
            return content.decode("utf-8")
        else:
            raise ValueError(f"不支持的文件格式: {ext}")
    
    @staticmethod
    def _parse_pdf(file_path: Path) -> str:
        """解析 PDF 文件"""
        try:
            from PyPDF2 import PdfReader
            
            reader = PdfReader(file_path)
            text_parts = []
            
            for page in reader.pages:
                text = page.extract_text()
                if text:
                    text_parts.append(text)
            
            return "\n".join(text_parts)
            
        except ImportError:
            raise ImportError("请安装 PyPDF2: pip install PyPDF2")
        except Exception as e:
            raise ValueError(f"PDF 解析失败: {e}")
    
    @staticmethod
    def _parse_pdf_bytes(content: bytes) -> str:
        """解析 PDF 字节内容"""
        try:
            from PyPDF2 import PdfReader
            
            reader = PdfReader(io.BytesIO(content))
            text_parts = []
            
            for page in reader.pages:
                text = page.extract_text()
                if text:
                    text_parts.append(text)
            
            return "\n".join(text_parts)
            
        except ImportError:
            raise ImportError("请安装 PyPDF2: pip install PyPDF2")
        except Exception as e:
            raise ValueError(f"PDF 解析失败: {e}")
    
    @staticmethod
    def _parse_word(file_path: Path) -> str:
        """解析 Word 文件"""
        try:
            from docx import Document
            
            doc = Document(file_path)
            text_parts = []
            
            for paragraph in doc.paragraphs:
                if paragraph.text.strip():
                    text_parts.append(paragraph.text)
            
            # 也提取表格内容
            for table in doc.tables:
                for row in table.rows:
                    row_text = []
                    for cell in row.cells:
                        if cell.text.strip():
                            row_text.append(cell.text.strip())
                    if row_text:
                        text_parts.append(" | ".join(row_text))
            
            return "\n".join(text_parts)
            
        except ImportError:
            raise ImportError("请安装 python-docx: pip install python-docx")
        except Exception as e:
            raise ValueError(f"Word 文件解析失败: {e}")
    
    @staticmethod
    def _parse_word_bytes(content: bytes) -> str:
        """解析 Word 字节内容"""
        try:
            from docx import Document
            
            doc = Document(io.BytesIO(content))
            text_parts = []
            
            for paragraph in doc.paragraphs:
                if paragraph.text.strip():
                    text_parts.append(paragraph.text)
            
            for table in doc.tables:
                for row in table.rows:
                    row_text = []
                    for cell in row.cells:
                        if cell.text.strip():
                            row_text.append(cell.text.strip())
                    if row_text:
                        text_parts.append(" | ".join(row_text))
            
            return "\n".join(text_parts)
            
        except ImportError:
            raise ImportError("请安装 python-docx: pip install python-docx")
        except Exception as e:
            raise ValueError(f"Word 文件解析失败: {e}")
    
    @staticmethod
    def _parse_text(file_path: Path) -> str:
        """解析文本文件"""
        try:
            return file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # 尝试其他编码
            try:
                return file_path.read_text(encoding="gbk")
            except:
                return file_path.read_text(encoding="utf-8", errors="ignore")
