from pathlib import Path
from jarvis.plugin_base import BasePlugin, tool, PluginError


class Plugin(BasePlugin):
    name = "documents"; category = "produttivita"; version = "1.0.0"
    description = "Lettura di PDF, Word e testo; estrazione e ricerca nei documenti"
    permissions = ["files.read", "files.write"]
    dependencies = {"python": [("pypdf", "pypdf"), ("docx", "python-docx")], "plugins": []}
    docs = "Legge solo file nelle cartelle autorizzate di computer_control."

    def _path(self, p):
        cc = self.ctx.manager.plugins.get("computer_control")
        return cc._safe(p) if cc else Path(p)

    @tool("Estrae il testo da PDF/DOCX/TXT/MD", {"path": {"type": "string"}, "max_chars": {"type": "integer"}}, ["path"], permission="files.read", external=True)
    def read_document(self, path, max_chars=20000):
        p = self._path(path); ext = p.suffix.lower()
        if ext == ".pdf":
            from pypdf import PdfReader
            text = "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
        elif ext == ".docx":
            import docx
            text = "\n".join(par.text for par in docx.Document(str(p)).paragraphs)
        elif ext in (".txt", ".md", ".csv", ".json"):
            text = p.read_text("utf-8", "replace")
        else:
            raise PluginError(f"formato non supportato: {ext}")
        return text[:max_chars]

    @tool("Cerca una parola nei documenti di una cartella", {"folder": {"type": "string"}, "query": {"type": "string"}}, ["folder", "query"], permission="files.read", external=True)
    def search_documents(self, folder, query):
        hits = []
        for f in self._path(folder).rglob("*"):
            if f.suffix.lower() in (".txt", ".md", ".csv", ".json") and f.stat().st_size < 2_000_000:
                for i, line in enumerate(f.read_text("utf-8", "replace").splitlines(), 1):
                    if query.lower() in line.lower():
                        hits.append(f"{f.name}:{i}: {line.strip()[:160]}")
                        if len(hits) >= 40: return "\n".join(hits)
        return "\n".join(hits) or "nessun risultato"

    @tool("Crea un documento Word (.docx) con titolo e paragrafi; '# ' all'inizio di una riga = titolo di sezione",
          {"path": {"type": "string"}, "title": {"type": "string"}, "content": {"type": "string"}}, ["path", "title", "content"], permission="files.write", sensitive=True)
    def create_docx(self, path, title, content):
        import docx
        p = self._path(path)
        if p.suffix.lower() != ".docx": raise PluginError("il file deve terminare con .docx")
        d = docx.Document(); d.add_heading(title, 0)
        for line in content.split("\n"):
            if line.startswith("# "): d.add_heading(line[2:], 1)
            elif line.strip(): d.add_paragraph(line)
        p.parent.mkdir(parents=True, exist_ok=True); d.save(str(p)); return {"created": str(p)}
