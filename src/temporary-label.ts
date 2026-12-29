import JsBarcode from "jsbarcode";

export function printTemporaryLabel(code: string, pieces: number, held: boolean, stock: "50x30" | "4x2") {
  const page = window.open("", "_blank");
  if (!page) throw Error("Allow pop-ups to print the temporary label.");
  page.opener = null;
  const doc = page.document;
  const style = doc.createElement("style");
  const [width, height] = stock === "50x30" ? [50, 30] : [101.6, 50.8];
  style.textContent = `@page {size: ${width}mm ${height}mm; margin: 0}
    body {font: 9pt Arial, sans-serif; margin: 2mm; text-align: center; color: black}
    p {margin: 0 0 1mm} svg {display: block; margin: auto; width: 42mm; height: 15mm}
    @media print {button {display: none}}`;
  doc.head.append(style);
  doc.title = code;
  const title = doc.createElement("p");
  title.textContent = "Temporary / " + pieces + " pcs" + (held ? " / QC HOLD" : "");
  const svg = doc.createElementNS("http://www.w3.org/2000/svg", "svg");
  JsBarcode(svg, code, { format: "CODE128C", width: 2, height: 62, margin: 20,
    marginTop: 0, marginBottom: 0, displayValue: false, background: "#ffffff", lineColor: "#000000" });
  const number = doc.createElement("p");
  number.textContent = code;
  const print = doc.createElement("button");
  print.textContent = "Print label";
  print.addEventListener("click", () => page.print());
  doc.body.append(title, svg, number, print);
}
