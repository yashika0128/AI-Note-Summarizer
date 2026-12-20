/*
 * Frontend logic — plain vanilla JavaScript, no frameworks.
 *
 * Flow:
 *   1. "Summarize" click -> POST the notes to /api/summarize as JSON.
 *   2. Backend replies with { result: { summary, tags, action_item } } or { error }.
 *   3. We render the result with DOM manipulation and remember it in `currentResult`.
 *   4. "Download as Markdown" turns `currentResult` into a .md string and saves it
 *      via a Blob + temporary anchor click.
 */

// ----- element references -------------------------------------------------
const notesInput = document.getElementById("notes-input");
const summarizeBtn = document.getElementById("summarize-btn");
const downloadBtn = document.getElementById("download-btn");
const uploadBtn = document.getElementById("upload-btn");
const pdfInput = document.getElementById("pdf-input");
const fileBadge = document.getElementById("file-badge");
const fileNameEl = document.getElementById("file-name");
const removeFileBtn = document.getElementById("remove-file-btn");
const statusEl = document.getElementById("status");
const resultPanel = document.getElementById("result-panel");
const summaryList = document.getElementById("summary-list");
const tagsList = document.getElementById("tags-list");
const actionItem = document.getElementById("action-item");

// Holds the last successful result so the download button always has data.
let currentResult = null;
// Holds the currently selected PDF (a File object) or null.
let currentPdf = null;

// ----- helpers -------------------------------------------------------------
function showStatus(message, type) {
  statusEl.textContent = message;
  statusEl.className = "status" + (type ? " " + type : "");
  statusEl.hidden = false;
}

function clearStatus() {
  statusEl.hidden = true;
  statusEl.textContent = "";
  statusEl.className = "status";
}

function setLoading(isLoading) {
  summarizeBtn.disabled = isLoading;
  uploadBtn.disabled = isLoading;
  summarizeBtn.textContent = isLoading ? "Summarizing..." : "Summarize";
}

// ----- PDF selection -------------------------------------------------------
function setPdf(file) {
  currentPdf = file;
  if (file) {
    fileNameEl.textContent = file.name;
    fileBadge.hidden = false;
  } else {
    fileBadge.hidden = true;
    fileNameEl.textContent = "";
    pdfInput.value = ""; // so picking the same file again still fires change
  }
}

// ----- summarize -----------------------------------------------------------
async function summarizeNotes() {
  const notes = notesInput.value.trim();

  // Client-side guard: need either pasted text or a selected PDF.
  if (!notes && !currentPdf) {
    showStatus("Please paste some notes or upload a PDF first.", "error");
    return;
  }

  setLoading(true);
  clearStatus();
  resultPanel.hidden = true;
  downloadBtn.hidden = true;
  currentResult = null;
  showStatus(
    currentPdf ? "Reading your PDF and summarizing..." : "Summarizing your notes...",
    "loading"
  );

  try {
    let response;
    if (currentPdf) {
      // PDF flow: send the file as multipart/form-data.
      const form = new FormData();
      form.append("pdf", currentPdf);
      response = await fetch("/api/summarize", { method: "POST", body: form });
    } else {
      // Pasted-text flow: send JSON.
      response = await fetch("/api/summarize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ notes: notes }),
      });
    }

    // Read the body as JSON, but tolerate an empty/invalid body on HTTP errors.
    let data = {};
    try {
      data = await response.json();
    } catch {
      data = {};
    }

    if (!response.ok) {
      // The backend always sends a human-readable { error } message.
      throw new Error(data.error || "Something went wrong. Please try again.");
    }

    currentResult = data.result;
    renderResult(currentResult);
    clearStatus();
    downloadBtn.hidden = false;
  } catch (err) {
    // Network failures and non-2xx responses both land here.
    showStatus(err.message || "Could not reach the server. Is app.py running?", "error");
  } finally {
    setLoading(false);
  }
}

// ----- rendering -----------------------------------------------------------
function renderResult(result) {
  // Summary bullets
  summaryList.innerHTML = "";
  result.summary.forEach(function (bullet) {
    const li = document.createElement("li");
    li.textContent = bullet; // textContent, never innerHTML -> no XSS from AI output
    summaryList.appendChild(li);
  });

  // Tags
  tagsList.innerHTML = "";
  result.tags.forEach(function (tag) {
    const span = document.createElement("span");
    span.className = "tag";
    span.textContent = tag;
    tagsList.appendChild(span);
  });

  // Action item
  actionItem.textContent = result.action_item;

  resultPanel.hidden = false;
}

// ----- download as markdown ------------------------------------------------
function buildMarkdown(result) {
  let md = "# Note Summary\n\n";
  md += "## Summary\n\n";
  result.summary.forEach(function (bullet) {
    md += "- " + bullet + "\n";
  });
  md += "\n## Key Concepts\n\n";
  result.tags.forEach(function (tag) {
    md += "- " + tag + "\n";
  });
  md += "\n## Suggested Action\n\n" + result.action_item + "\n";
  return md;
}

function downloadMarkdown() {
  if (!currentResult) return;

  const markdown = buildMarkdown(currentResult);

  // Create an in-memory file and click a temporary link to save it.
  const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "note-summary.md";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url); // free the memory right away
}

// ----- event wiring --------------------------------------------------------
summarizeBtn.addEventListener("click", summarizeNotes);
downloadBtn.addEventListener("click", downloadMarkdown);
uploadBtn.addEventListener("click", function () {
  pdfInput.click(); // open the native file picker, filtered to .pdf
});
pdfInput.addEventListener("change", function () {
  if (pdfInput.files.length > 0) setPdf(pdfInput.files[0]);
});
removeFileBtn.addEventListener("click", function () {
  setPdf(null);
});
// Ctrl/Cmd + Enter inside the textarea also triggers a summary.
notesInput.addEventListener("keydown", function (e) {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
    e.preventDefault(); // avoid a browser dialog on some platforms
    summarizeNotes();
  }
});
