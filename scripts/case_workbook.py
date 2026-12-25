"""Deterministic OOXML, with text-only cells even for untrusted spreadsheet inputs."""
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_STORED, ZipFile, ZipInfo
import re

from gate_checks import require

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def column(n):
    result = ""
    while n:
        n, digit = divmod(n - 1, 26)
        result = chr(65 + digit) + result
    return result


def value(text):
    text = str(text)
    require(len(text.encode("utf-16-le")) <= 65534, "Excel cell limit exceeded, split the test fixture")
    text = re.sub(r"_x[0-9a-fA-F]{4}_", lambda m: "_x005F_" + m[0][1:], text)
    return escape(re.sub(r"[\x00-\x08\x0b-\x1f\ufffe\uffff]", lambda m: f"_x{ord(m[0]):04X}_", text))


def workbook(tables):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as book:
        def write(name, content):
            item = ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            item.create_system = 0
            book.writestr(item, content.encode("utf8"), compress_type=ZIP_STORED)

        def relationships(name, pairs):
            body = "".join(f'<Relationship Id="rId{i}" Type="{REL}/{kind}" Target="{path}"/>'
                           for i, (kind, path) in enumerate(pairs, 1))
            write(name, '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                  + body + '</Relationships>')

        relationships("_rels/.rels", [("officeDocument", "xl/workbook.xml")])
        links, sheets, overrides = [], [], []
        for i, (title, (headers, rows)) in enumerate(tables.items(), 1):
            path = f"worksheets/sheet{i}.xml"
            sheets.append(f'<sheet name="{title}" sheetId="{i}" r:id="rId{i}"/>')
            links.append(("worksheet", path))
            overrides.append(("xl/" + path, "worksheet"))
            xml = [f'<worksheet xmlns="{NS}"><sheetViews><sheetView workbookViewId="0">',
                   '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>',
                   '</sheetView></sheetViews><cols>']
            for n, text in enumerate(headers, 1):
                width = 48 if text in ("验收标准", "执行步骤", "测试数据", "断言", "复核依据") else 26
                xml.append(f'<col min="{n}" max="{n}" width="{width}" customWidth="1"/>')
            xml.append("</cols><sheetData>")
            for r, cells in enumerate([headers, *rows], 1):
                require(r <= 1048576 and len(cells) == len(headers), "invalid case workbook row")
                xml.append(f'<row r="{r}" ht="{28 if r == 1 else 62}" customHeight="1">')
                for c, text in enumerate(cells, 1):
                    xml.append(f'<c r="{column(c)}{r}" s="{1 if r == 1 else 2}" t="inlineStr">'
                               f'<is><t xml:space="preserve">{value(text)}</t></is></c>')
                xml.append("</row>")
            xml.append(f'</sheetData><autoFilter ref="A1:{column(len(headers))}{r}"/></worksheet>')
            write("xl/" + path, "".join(xml))
        links.append(("styles", "styles.xml"))
        relationships("xl/_rels/workbook.xml.rels", links)
        write("xl/workbook.xml", f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>' +
              "".join(sheets) + "</sheets></workbook>")
        write("xl/styles.xml", f'<styleSheet xmlns="{NS}">' + """
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>
<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF155464"/></patternFill></fill></fills>
<borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>""")
        types = "".join(f'<Override PartName="/{p}" ContentType="application/vnd.openxmlformats-officedocument.'
                        f'spreadsheetml.{t}+xml"/>' for p, t in [*overrides, ("xl/workbook.xml", "sheet.main"),
                                                                ("xl/styles.xml", "styles")])
        write("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>' + types + "</Types>")
    return buffer.getvalue()
