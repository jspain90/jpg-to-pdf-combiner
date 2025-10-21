#Python script to convert JPGs -> per-page PDFs,
# then merges them into a single PDF, preserving correct page order.
#
# Notes:
# - Files are sorted by the numeric value in the filename (e.g., "00002", "12", etc.).
# - EXIF orientation is respected 
# - Each image is saved as its own PDF (in output_dir/single_pages/), then merged into output_dir/<merged-name>.
#
# Basic usage
#python convert_images_to_pdf.py --input-dir "/path/to/jpgs" --output-dir "/path/to/out"
#
# Custom name for the combined PDF
#python convert_images_to_pdf.py --input-dir "/path/to/jpgs" --output-dir "/path/to/out" --merged-name "my_book.pdf"
#
# Explicit extensions if needed
#python convert_images_to_pdf.py --input-dir "/path/to/jpgs" --output-dir "/path/to/out" --exts .jpg .jpeg .JPG

import argparse
import re
import sys
from pathlib import Path
from typing import List, Tuple, Dict
from PIL import Image, ImageOps
from pypdf import PdfWriter, PdfReader


def find_image_files(input_dir: Path, exts: Tuple[str, ...]) -> List[Path]:
    """Return a list of image files under input_dir matching given extensions."""
    paths = []
    for ext in exts:
        paths.extend(sorted(input_dir.glob(f"*{ext}")))
    return list(paths)

def numeric_key(path: Path) -> Tuple[int, str]:
    """
    Sort key that prioritizes the first integer found in the filename (e.g., "00002" -> 2).
    Fallback to the full name to ensure deterministic ordering if no digits are present.
    """
    m = re.search(r"(\d+)", path.stem)
    if m:
        try:
            return (int(m.group(1)), path.name)
        except ValueError:
            pass
    return (sys.maxsize, path.name)

def dedupe_by_stem_preserve_order(paths: List[Path]) -> List[Path]:
    """
    De-duplicate by lowercase stem after sorting. Keeps the first occurrence.
    Warn if duplicates are removed.
    """
    seen: Dict[str, Path] = {}
    deduped: List[Path] = []
    dups: Dict[str, int] = {}

    for p in paths:
        key = p.stem.lower()
        if key not in seen:
            seen[key] = p
            deduped.append(p)
        else:
            dups[key] = dups.get(key, 1) + 1

    if dups:
        print("! Warning: Detected files with identical stems (e.g., 00002.jpg and 00002.jpeg).")
        for k, count in list(dups.items())[:10]:
            print(f"    stem '{k}' had {count} duplicates; kept the first and skipped the rest.")
        if len(dups) > 10:
            print(f"    (+ {len(dups) - 10} more stems with duplicates)")
    return deduped

def save_image_as_pdf(image_path: Path, pdf_path: Path, dpi: int = 300) -> None:
    """
    Open image, apply EXIF-based orientation fix, convert to RGB if needed,
    and save as a single-page PDF.
    """
    with Image.open(image_path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode != "RGB":
            im = im.convert("RGB")
        im.save(pdf_path, "PDF", resolution=dpi)

def batch_convert_images_to_pdfs(
    images: List[Path], out_dir: Path, dpi: int = 300
) -> List[Path]:
    """Convert a list of images to individual PDFs. Returns list of created PDF paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    created = []
    for idx, img in enumerate(images, 1):
        out_pdf = out_dir / f"{img.stem}.pdf"
        save_image_as_pdf(img, out_pdf, dpi=dpi)
        print(f"[{idx}/{len(images)}] Wrote {out_pdf}")
        created.append(out_pdf)
    return created

def unique_paths_preserve_order(paths: List[Path]) -> List[Path]:
    """Remove duplicate paths while preserving order."""
    seen = set()
    result = []
    for p in paths:
        s = str(p.resolve())
        if s not in seen:
            seen.add(s)
            result.append(p)
    return result

def merge_pdfs(pdf_paths: List[Path], merged_path: Path) -> None:
    """Merge multiple single-page PDFs into one PDF in the same order."""
    # Final safety: unique by resolved path
    pdf_paths = unique_paths_preserve_order(pdf_paths)

    writer = PdfWriter()
    for idx, p in enumerate(pdf_paths, 1):
        reader = PdfReader(str(p))
        for page in reader.pages:
            writer.add_page(page)
        if idx % 25 == 0 or idx == len(pdf_paths):
            print(f"  Merged {idx}/{len(pdf_paths)} PDFs...")
    merged_path.parent.mkdir(parents=True, exist_ok=True)
    with merged_path.open("wb") as f:
        writer.write(f)
    print(f"✓ Combined PDF written to: {merged_path}")


def warn_if_non_sequential(images: List[Path]) -> None:
    """
    If filenames contain numbers (e.g., 00002, 00003...), warn if there are gaps.
    """
    nums = []
    for p in images:
        m = re.search(r"(\d+)", p.stem)
        if m:
            try:
                nums.append(int(m.group(1)))
            except ValueError:
                pass
    if nums:
        nums_sorted = sorted(nums)
        gaps = []
        for a, b in zip(nums_sorted, nums_sorted[1:]):
            if b != a + 1:
                gaps.append((a, b))
        if gaps:
            print("! Warning: Detected potential gaps in numeric sequence:")
            for a, b in gaps[:10]:
                missing_preview = list(range(a + 1, b))[:5]
                suffix = " ..." if b - a > 6 else ""
                print(f"    ... {a} -> {b} (missing {missing_preview}{suffix})")
            if len(gaps) > 10:
                print(f"    (+ {len(gaps) - 10} more)")

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert JPGs to individual PDFs, then merge into a single PDF (sorted by numeric filename)."
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        type=Path,
        help="Directory containing JPG files (e.g., 00002.jpg, 00003.jpg...).",
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="Directory to write per-page PDFs and the merged PDF.",
    )
    parser.add_argument(
        "--exts",
        nargs="+",
        default=[".jpg", ".jpeg", ".JPG", ".JPEG"],
        help="Image extensions to include (space-separated).",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=300,
        help="DPI metadata to embed when saving PDFs (does not change pixels). Default: 300.",
    )
    parser.add_argument(
        "--merged-name",
        type=str,
        default="book_combined.pdf",
        help="Filename for the final combined PDF (within output-dir).",
    )
    parser.add_argument(
        "--single-pages-subdir",
        type=str,
        default="single_pages",
        help="Subdirectory under output-dir where individual PDFs are saved.",
    )
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    input_dir: Path = args.input_dir
    output_dir: Path = args.output_dir
    exts = tuple(args.exts)
    dpi = args.dpi
    merged_name = args.merged_name
    single_pages = output_dir / args.single_pages_subdir

    if not input_dir.exists():
        print(f"Error: Input dir does not exist: {input_dir}", file=sys.stderr)
        sys.exit(1)

    # 1) Collect images and sort by numeric value in filename
    images = find_image_files(input_dir, exts)
    if not images:
        print(f"No images found in {input_dir} with extensions: {exts}", file=sys.stderr)
        sys.exit(2)

    images_sorted = sorted(images, key=numeric_key)

    # 1a) Dedupe by stem (handles 00002.jpg + 00002.jpeg, etc.); warns if it happens
    images_sorted = dedupe_by_stem_preserve_order(images_sorted)

    print(f"Found {len(images_sorted)} images after de-duplication.")
    warn_if_non_sequential(images_sorted)

    # 2) Convert to single-page PDFs
    print("Converting images to single-page PDFs...")
    pdf_paths = batch_convert_images_to_pdfs(images_sorted, single_pages, dpi=dpi)

    # 2a) Safety: ensure unique paths in the merge list
    pdf_paths = unique_paths_preserve_order(pdf_paths)

    # 3) Merge PDFs
    merged_path = output_dir / merged_name
    print("Merging single-page PDFs into final document...")
    merge_pdfs(pdf_paths, merged_path)

    print("Done.")

if __name__ == "__main__":
    main()