/** Real .docx (OOXML) from the Word-oriented HTML the contract renderer already builds. */

function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i += 1) {
    c ^= bytes[i];
    for (let k = 0; k < 8; k += 1) c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
  }
  return (~c) >>> 0;
}

function utf8(text) {
  return new TextEncoder().encode(String(text));
}

function concat(chunks) {
  const len = chunks.reduce((n, c) => n + c.length, 0);
  const out = new Uint8Array(len);
  let o = 0;
  chunks.forEach((c) => {
    out.set(c, o);
    o += c.length;
  });
  return out;
}

function u16(n) {
  return new Uint8Array([n & 255, (n >> 8) & 255]);
}
function u32(n) {
  return new Uint8Array([n & 255, (n >> 8) & 255, (n >> 16) & 255, (n >>> 24) & 255]);
}

/** ZIP method 0 (store). Word opens this without Deflate. */
function zipStore(files) {
  const locals = [];
  const centrals = [];
  let offset = 0;
  files.forEach(({ name, data }) => {
    const nameBytes = utf8(name);
    const crc = crc32(data);
    const local = concat([
      u32(0x04034b50),
      u16(20),
      u16(0),
      u16(0),
      u16(0),
      u16(0),
      u32(crc),
      u32(data.length),
      u32(data.length),
      u16(nameBytes.length),
      u16(0),
      nameBytes,
      data,
    ]);
    locals.push(local);
    centrals.push(
      concat([
        u32(0x02014b50),
        u16(20),
        u16(20),
        u16(0),
        u16(0),
        u16(0),
        u16(0),
        u32(crc),
        u32(data.length),
        u32(data.length),
        u16(nameBytes.length),
        u16(0),
        u16(0),
        u16(0),
        u16(0),
        u32(0),
        u32(offset),
        nameBytes,
      ]),
    );
    offset += local.length;
  });
  const central = concat(centrals);
  const eocd = concat([
    u32(0x06054b50),
    u16(0),
    u16(0),
    u16(files.length),
    u16(files.length),
    u32(central.length),
    u32(offset),
    u16(0),
  ]);
  return concat([...locals, central, eocd]);
}

function xmlEscape(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function cls(el) {
  return String(el.getAttribute?.("class") || "");
}

function has(el, name) {
  return cls(el).split(/\s+/).includes(name);
}

function alignOf(el) {
  const c = cls(el);
  if (/sheet-title|sheet-sub|sheet-kicker|sheet-invoice-title|\bcenter\b/.test(c)) return "center";
  if (el.tagName === "TD" || el.tagName === "TH") {
    const style = el.getAttribute("style") || "";
    if (/text-align:\s*right/i.test(style)) return "right";
    if (/text-align:\s*center/i.test(style)) return "center";
  }
  if (has(el, "sheet-p") || has(el, "preamble")) return "both";
  return "left";
}

function isPageBreak(el) {
  if (!el || el.nodeType !== 1 || el.tagName !== "BR") return false;
  if (el.hasAttribute("data-break")) return true;
  return /page-break/i.test(el.getAttribute("style") || "");
}

function runProps({ bold = false, italic = false, size = 24 } = {}) {
  return `<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>${
    bold ? "<w:b/>" : ""
  }${italic ? "<w:i/>" : ""}${size !== 24 ? `<w:sz w:val="${size}"/><w:szCs w:val="${size}"/>` : '<w:sz w:val="24"/><w:szCs w:val="24"/>'}</w:rPr>`;
}

function textRun(text, props) {
  if (!text) return "";
  return `<w:r>${runProps(props)}<w:t xml:space="preserve">${xmlEscape(text)}</w:t></w:r>`;
}

function paragraph(inner, { align = "left", before = 0, after = 120, indent = 0, pageBreak = false } = {}) {
  const jc = align === "both" ? "both" : align === "center" ? "center" : align === "right" ? "right" : "left";
  const ind = indent ? `<w:ind w:firstLine="${indent}"/>` : "";
  const br = pageBreak ? `<w:r>${runProps()}<w:br w:type="page"/></w:r>` : "";
  return `<w:p><w:pPr><w:jc w:val="${jc}"/><w:spacing w:before="${before}" w:after="${after}" w:line="276" w:lineRule="auto"/>${ind}</w:pPr>${br}${inner}</w:p>`;
}

function inlineRuns(node, props) {
  let out = "";
  node.childNodes.forEach((child) => {
    if (child.nodeType === 3) {
      out += textRun(child.textContent.replace(/\s+/g, " "), props);
      return;
    }
    if (child.nodeType !== 1) return;
    if (child.tagName === "BR") {
      if (!isPageBreak(child)) out += `<w:r>${runProps(props)}<w:br/></w:r>`;
      return;
    }
    const next = { ...props };
    if (child.tagName === "B" || child.tagName === "STRONG") next.bold = true;
    if (child.tagName === "I" || child.tagName === "EM") next.italic = true;
    out += inlineRuns(child, next);
  });
  return out;
}

function propsForBlock(el) {
  const c = cls(el);
  const props = { bold: false, italic: false, size: 24 };
  if (el.tagName === "H1" || has(el, "sheet-title")) {
    props.bold = true;
    props.size = 28;
  } else if (el.tagName === "H2" || has(el, "sheet-h") || has(el, "sign-title") || has(el, "sheet-invoice-title")) {
    props.bold = true;
  }
  if (has(el, "sheet-note") || has(el, "sign-role") || has(el, "sheet-sub")) props.italic = true;
  if (has(el, "sheet-kicker") || has(el, "sheet-note")) props.size = 20;
  if (el.tagName === "TH") props.bold = true;
  if (/sheet-table/.test(c) && el.tagName === "TH") props.size = 18;
  return props;
}

function blockParagraph(el) {
  const text = (el.textContent || "").replace(/\u00a0/g, " ").trim();
  const tight = has(el, "sheet-line");
  if (!text && !el.querySelector("br")) {
    if (!tight) return "";
    return paragraph(textRun("\u00a0", propsForBlock(el)), { align: "left", after: 0 });
  }
  const after = tight ? 0 : has(el, "letter-line") || has(el, "sign-line-text") || has(el, "sign-title") ? 40 : 120;
  return paragraph(inlineRuns(el, propsForBlock(el)), {
    align: tight ? "left" : alignOf(el),
    after,
    indent: has(el, "preamble") ? 420 : 0,
  });
}

const images = [];

function imageParagraph(img) {
  const src = img.getAttribute("src") || "";
  const match = src.match(/^data:image\/(png|jpeg|jpg);base64,(.+)$/i);
  if (!match) return "";
  const ext = match[1].toLowerCase() === "png" ? "png" : "jpeg";
  const bytes = Uint8Array.from(atob(match[2]), (ch) => ch.charCodeAt(0));
  images.push({ ext, bytes });
  const id = images.length;
  const cx = 90 * 9525;
  const cy = 62 * 9525;
  return paragraph(
    `<w:r><w:drawing>
      <wp:inline distT="0" distB="0" distL="0" distR="0">
        <wp:extent cx="${cx}" cy="${cy}"/>
        <wp:docPr id="${id}" name="image${id}"/>
        <wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/></wp:cNvGraphicFramePr>
        <a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
          <a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
            <pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">
              <pic:nvPicPr><pic:cNvPr id="${id}" name="image${id}"/><pic:cNvPicPr/></pic:nvPicPr>
              <pic:blipFill><a:blip r:embed="rId${id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
              <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
            </pic:pic>
          </a:graphicData>
        </a:graphic>
      </wp:inline>
    </w:drawing></w:r>`,
    { after: 80 },
  );
}

function borderXml(on) {
  const val = on ? "single" : "nil";
  const sz = on ? ' w:sz="4"' : "";
  return ["top", "left", "bottom", "right", "insideH", "insideV"]
    .map((edge) => `<w:${edge} w:val="${val}" w:color="000000"${sz}/>`)
    .join("");
}

function cellXml(cell, width) {
  const bits = [];
  const blocks = [...cell.children];
  if (!blocks.length) bits.push(paragraph(inlineRuns(cell, propsForBlock(cell)), { after: 40 }));
  blocks.forEach((child) => {
    if (child.tagName === "IMG") bits.push(imageParagraph(child));
    else if (/^H[1-6]$/.test(child.tagName) || child.tagName === "P") bits.push(blockParagraph(child));
    else bits.push(paragraph(inlineRuns(child, propsForBlock(child)), { align: alignOf(child), after: 40 }));
  });
  if (!bits.length) bits.push(paragraph("", { after: 40 }));
  return `<w:tc><w:tcPr><w:tcW w:w="${width}" w:type="dxa"/>${
    cell.tagName === "TH" ? '<w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/>' : ""
  }</w:tcPr>${bits.join("")}</w:tc>`;
}

function tableXml(table) {
  const bordered = has(table, "sheet-kv") || has(table, "sheet-table");
  const rows = [...table.querySelectorAll(":scope > thead > tr, :scope > tbody > tr, :scope > tr")];
  if (!rows.length) return "";
  const colCount = Math.max(...rows.map((row) => row.children.length), 1);
  const total = 9638;
  const body = rows
    .map((row) => {
      const cells = [...row.children];
      const width = Math.floor(total / cells.length);
      return `<w:tr>${cells.map((cell) => cellXml(cell, width)).join("")}</w:tr>`;
    })
    .join("");
  return `<w:tbl><w:tblPr><w:tblW w:w="${total}" w:type="dxa"/><w:tblBorders>${borderXml(
    bordered,
  )}</w:tblBorders></w:tblPr><w:tblGrid>${Array.from({ length: colCount }, () => `<w:gridCol w:w="${Math.floor(total / colCount)}"/>`).join("")}</w:tblGrid>${body}</w:tbl>`;
}

function pageBreakPara() {
  return paragraph("", { pageBreak: true, after: 0 });
}

function walk(node, parts, { breakBefore = false } = {}) {
  if (node.nodeType !== 1) return;
  if (node.tagName === "STYLE" || node.tagName === "SCRIPT" || node.tagName === "HEAD") return;
  if (isPageBreak(node)) {
    parts.push(pageBreakPara());
    return;
  }
  if (breakBefore) parts.push(pageBreakPara());
  if (node.tagName === "IMG") {
    parts.push(imageParagraph(node));
    return;
  }
  if (node.tagName === "TABLE") {
    parts.push(tableXml(node));
    return;
  }
  if (/^H[1-6]$/.test(node.tagName) || node.tagName === "P") {
    const block = blockParagraph(node);
    if (block) parts.push(block);
    return;
  }
  // Annex embedded in the contract starts on its own page. A standalone annex sheet
  // already has a page-break marker before it.
  const annexBreak = has(node, "sheet-annex") && !has(node, "sheet-annex-only");
  let pending = annexBreak;
  [...node.childNodes].forEach((child) => {
    if (child.nodeType === 3 && child.textContent.trim()) {
      if (pending) parts.push(pageBreakPara());
      parts.push(paragraph(textRun(child.textContent.trim(), { size: 24 }), { after: 80 }));
      pending = false;
      return;
    }
    if (child.nodeType !== 1) return;
    walk(child, parts, { breakBefore: pending });
    pending = false;
  });
}

function contentTypes(imageFiles) {
  const seen = new Set();
  const extras = imageFiles
    .filter((file) => (seen.has(file.ext) ? false : seen.add(file.ext)))
    .map((file) => {
      const png = file.ext === "png";
      return `<Default Extension="${png ? "png" : "jpeg"}" ContentType="${png ? "image/png" : "image/jpeg"}"/>`;
    })
    .join("");
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  ${extras}
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>`;
}

const RELS = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>`;

function documentRels(imageFiles) {
  const items = imageFiles
    .map(
      (file, i) =>
        `<Relationship Id="rId${i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/${file.name}"/>`,
    )
    .join("");
  const styleId = imageFiles.length + 1;
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  ${items}
  <Relationship Id="rId${styleId}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>`;
}

const STYLES = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults><w:rPrDefault><w:rPr>
    <w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>
    <w:sz w:val="24"/><w:szCs w:val="24"/>
  </w:rPr></w:rPrDefault></w:docDefaults>
</w:styles>`;

export function htmlToDocxBytes(html) {
  images.length = 0;
  const doc = new DOMParser().parseFromString(html, "text/html");
  const parts = [];
  walk(doc.body, parts);
  if (!parts.length) parts.push(paragraph(textRun(" ", {}), { after: 0 }));
  const documentXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">
  <w:body>
    ${parts.join("")}
    <w:sectPr>
      <w:pgSz w:w="11906" w:h="16838"/>
      <w:pgMar w:top="851" w:right="851" w:bottom="851" w:left="1134" w:header="340" w:footer="340"/>
    </w:sectPr>
  </w:body>
</w:document>`;
  const imageFiles = images.map((img, i) => ({
    name: `image${i + 1}.${img.ext === "png" ? "png" : "jpeg"}`,
    ext: img.ext === "png" ? "png" : "jpeg",
    bytes: img.bytes,
  }));
  const files = [
    { name: "[Content_Types].xml", data: utf8(contentTypes(imageFiles)) },
    { name: "_rels/.rels", data: utf8(RELS) },
    { name: "word/document.xml", data: utf8(documentXml) },
    { name: "word/styles.xml", data: utf8(STYLES) },
    { name: "word/_rels/document.xml.rels", data: utf8(documentRels(imageFiles)) },
    ...imageFiles.map((file) => ({ name: `word/media/${file.name}`, data: file.bytes })),
  ];
  return zipStore(files);
}

export function htmlToDocxBlob(html) {
  const bytes = htmlToDocxBytes(html);
  return new Blob([bytes], {
    type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  });
}
