"""Career Lab document processing, in memory and outside learner and ERP storage."""
import re
from io import BytesIO
from typing import Annotated, Literal
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from defusedxml.ElementTree import fromstring
from fastapi import APIRouter, Body, Request, Response
from pydantic import Field, model_validator
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate

import extract
import lab
from domain import Model, require

router = APIRouter()
File = Annotated[bytes, Body(media_type="application/octet-stream", max_length=1_000_000)]
Short = Annotated[str, Field(max_length=150)]
Text = Annotated[str, Field(max_length=2800)]
WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class CV(Model):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    role: Annotated[str, Field(min_length=1, max_length=100)]
    email: Annotated[str, Field(max_length=150, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
    phone: Short = ""
    location: Short = ""
    link: Short = ""
    profile: Text = ""
    skills: Text = ""
    education: Text = ""
    work: Text = ""
    projects: Text = ""
    training: Text = ""
    layout: Literal["graduate", "professional"]

    @model_validator(mode="after")
    def check_content(self):
        require(any((self.education, self.projects, self.work)), "Add education, a project or experience.")
        require(not any(re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", s)
                        for s in self.model_dump().values()), "Remove invalid control characters.")
        return self

    def lines(self):
        yield "name", self.name
        yield "role", self.role
        yield "text", "  |  ".join(s for s in (self.email, self.phone, self.location) if s)
        if self.link:
            yield "text", self.link
        order = [("Education", self.education), ("Projects", self.projects), ("Experience", self.work)]
        if self.layout == "professional":
            order.reverse()
        for label, value in [("Profile", self.profile), ("Skills", self.skills), *order, ("Training", self.training)]:
            if value:
                yield "heading", label
                for line in value.splitlines():
                    if line.strip():
                        yield "text", line.strip()


def check_archive(raw):
    with ZipFile(BytesIO(raw)) as archive:
        files = archive.infolist()
        require(len(files) <= 120 and sum(f.file_size for f in files) <= 4_000_000
                and not any(f.flag_bits & 1 or f.filename.lower().endswith(".bin")
                            or "externallinks/" in f.filename.lower() for f in files),
                "Use a small, unencrypted Office file without macros or external workbooks.")


@router.post("/import")
def read_cv(raw: File, request: Request):
    lab.allow_request(request, "career-import", 10)
    if raw.startswith(b"%PDF-"):
        text = extract.pdf_text(raw)
    else:
        try:
            check_archive(raw)
            with ZipFile(BytesIO(raw)) as archive:
                root = fromstring(archive.read("word/document.xml"), forbid_dtd=True)
            text = "\n".join("".join(t.text or "" for t in p.iter(f"{{{WORD}}}t"))
                             for p in root.iter(f"{{{WORD}}}p"))
        except Exception as exc:
            raise ValueError("Use an unencrypted text PDF or DOCX under 1 MB.") from exc
    require(0 < len(text.strip()) <= 18000, "Use a CV with 1 to 18,000 readable characters.")
    return {"text": text}


def document(cv):
    stream = BytesIO()
    paragraphs = []
    for kind, value in cv.lines():
        size = {"name": 40, "role": 26, "heading": 23, "text": 21}[kind]
        bold = "<w:b/>" if kind != "text" else ""
        keep = "<w:keepNext/>" if kind != "text" else ""
        colour = "086550" if kind in ("heading", "role") else "172E27"
        before = 190 if kind == "heading" else 0
        paragraphs.append(
            f'<w:p><w:pPr>{keep}<w:spacing w:before="{before}" w:after="80"/></w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>{bold}'
            f'<w:color w:val="{colour}"/><w:sz w:val="{size}"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(value)}</w:t></w:r></w:p>'
        )
    with ZipFile(stream, "w", ZIP_DEFLATED) as out:
        out.writestr("[Content_Types].xml",
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Override PartName="/word/document.xml" ContentType="' + DOCX + '.main+xml"/></Types>')
        out.writestr("_rels/.rels",
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"'
                     ' Target="word/document.xml"/></Relationships>')
        out.writestr("word/document.xml", f'<w:document xmlns:w="{WORD}"><w:body>' + "".join(paragraphs) +
                     '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                     '<w:pgMar w:top="960" w:right="980" w:bottom="960" w:left="980" w:header="360" w:footer="360" w:gutter="0"/>'
                     '</w:sectPr></w:body></w:document>')
    return stream.getvalue()


def pdf(cv):
    stream = BytesIO()
    story = []
    for kind, value in cv.lines():
        try:
            value.encode("cp1252")
        except UnicodeEncodeError:
            raise ValueError("Use Print / Save PDF or Word for Bangla or other Unicode text.") from None
        size = {"name": 20, "role": 13, "heading": 12, "text": 10.5}[kind]
        style = ParagraphStyle(kind, fontName="Helvetica" if kind == "text" else "Helvetica-Bold",
                               fontSize=size, leading=size * 1.36, spaceAfter=4, spaceBefore=10 if kind == "heading" else 0,
                               textColor="#086550" if kind in ("heading", "role") else "#172E27",
                               keepWithNext=kind != "text")
        story.append(Paragraph(escape(value), style))
    SimpleDocTemplate(stream, pagesize=A4, title="Curriculum vitae", leftMargin=46, rightMargin=46,
                      topMargin=43, bottomMargin=43).build(story)
    return stream.getvalue()


@router.post("/docx")
def export_docx(cv: CV, request: Request):
    lab.allow_request(request, "career-export", 20)
    return Response(document(cv), media_type=DOCX, headers={"Content-Disposition": 'attachment; filename="CV.docx"'})


@router.post("/pdf")
def export_pdf(cv: CV, request: Request):
    lab.allow_request(request, "career-export", 20)
    return Response(pdf(cv), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="CV.pdf"'})
