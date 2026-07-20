import sys
import fitz

def split_pdf(src, outdir, chunk_size=3):
    doc = fitz.open(src)
    n = doc.page_count
    stem = src.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    paths = []
    for start in range(0, n, chunk_size):
        end = min(start + chunk_size, n) - 1
        out = fitz.open()
        out.insert_pdf(doc, from_page=start, to_page=end)
        path = f"{outdir}/{stem}_p{start+1}-{end+1}.pdf"
        out.save(path)
        out.close()
        paths.append(path)
    doc.close()
    return paths

if __name__ == "__main__":
    src, outdir = sys.argv[1], sys.argv[2]
    chunk_size = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    for p in split_pdf(src, outdir, chunk_size):
        print(p)
