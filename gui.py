"""Simple desktop interface for converting PDFs for Kindle."""

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from converter import convert_pdf


PURPLE = "#8b43ff"
BACKGROUND = "#08080b"
PANEL = "#111116"
TEXT = "#f5f2fa"
MUTED = "#a6a1b0"


class KindleConverterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("PDF to Kindle")
        self.root.geometry("760x700")
        self.root.minsize(620, 560)
        self.root.configure(bg=BACKGROUND)
        self.events = queue.Queue()
        self.busy = False
        self._build_window()
        self.root.after(100, self._process_events)

    def _build_window(self):
        shell = tk.Frame(self.root, bg=BACKGROUND, highlightbackground="#37343d", highlightthickness=1)
        shell.pack(fill="both", expand=True, padx=36, pady=28)

        title = tk.Frame(shell, bg=BACKGROUND)
        title.pack(pady=(32, 0))
        tk.Label(title, text="PDF TO", bg=BACKGROUND, fg=TEXT, font=("Arial", 23)).pack(side="left")
        tk.Label(title, text=" KINDLE", bg=BACKGROUND, fg=PURPLE, font=("Arial", 23, "bold")).pack(side="left")

        self._draw_cat(shell)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Purple.Horizontal.TProgressbar", troughcolor="#29252f",
            background=PURPLE, bordercolor="#29252f", lightcolor=PURPLE,
            darkcolor=PURPLE,
        )
        self.progress = ttk.Progressbar(shell, mode="determinate", maximum=100)
        self.progress.configure(style="Purple.Horizontal.TProgressbar")

        self.convert_button = tk.Button(
            shell, text="CONVERT   ↓", command=self._begin_setup,
            bg=PURPLE, fg="white", activebackground="#a46aff", activeforeground="white",
            relief="flat", font=("Arial", 15, "bold"), padx=38, pady=14,
            cursor="hand2", disabledforeground="#aaa",
        )
        self.convert_button.pack(side="bottom", pady=(10, 34))

        self.progress.pack(side="bottom", fill="x", padx=90, pady=(8, 0))
        self.error_label = tk.Label(
            shell, text="", bg=BACKGROUND, fg="#ff7777", font=("Arial", 10),
            wraplength=540, justify="center",
        )
        self.error_label.pack(side="bottom", padx=24, pady=(0, 4))
        self.status = tk.Label(
            shell, text="Choose a PDF to get started.", bg=BACKGROUND, fg=MUTED,
            font=("Arial", 11), wraplength=520,
        )
        self.status.pack(side="bottom", pady=(0, 14))

    def _draw_cat(self, parent):
        canvas = tk.Canvas(parent, width=260, height=210, bg=BACKGROUND, highlightthickness=0)
        canvas.pack(expand=True)
        stroke = "#f5f2fa"
        canvas.create_line(55, 72, 42, 26, 92, 48, 130, 35, 168, 48, 218, 26, 205, 78,
                           smooth=True, width=5, fill=stroke, capstyle="round", joinstyle="round")
        canvas.create_oval(44, 52, 216, 178, outline=stroke, width=5)
        canvas.create_line(83, 105, 103, 105, fill=stroke, width=4, capstyle="round")
        canvas.create_line(157, 105, 177, 105, fill=stroke, width=4, capstyle="round")
        canvas.create_line(122, 126, 130, 131, 138, 126, fill=stroke, width=3, smooth=True)

    def _begin_setup(self):
        if self.busy:
            return
        pdf_path = filedialog.askopenfilename(
            title="Choose a PDF", filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")]
        )
        if not pdf_path:
            return
        self._show_options(Path(pdf_path))

    def _show_options(self, pdf_path):
        dialog = tk.Toplevel(self.root)
        dialog.title("Conversion options")
        dialog.configure(bg=PANEL)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        tk.Label(dialog, text="Conversion options", bg=PANEL, fg=TEXT,
                 font=("Arial", 16, "bold")).pack(anchor="w", padx=22, pady=(20, 12))
        tk.Label(dialog, text=pdf_path.name, bg=PANEL, fg=MUTED,
                 wraplength=380).pack(anchor="w", padx=22, pady=(0, 14))

        output_var = tk.StringVar(value=str(Path.cwd() / "output"))
        folder_row = tk.Frame(dialog, bg=PANEL)
        folder_row.pack(fill="x", padx=22)
        tk.Label(folder_row, text="Save to", bg=PANEL, fg=TEXT).pack(anchor="w")
        entry = tk.Entry(folder_row, textvariable=output_var, width=42)
        entry.pack(side="left", fill="x", expand=True, pady=(5, 0))

        def choose_folder():
            folder = filedialog.askdirectory(initialdir=output_var.get(), parent=dialog)
            if folder:
                output_var.set(folder)

        tk.Button(folder_row, text="Browse", command=choose_folder).pack(side="left", padx=(8, 0), pady=(5, 0))

        epub_var = tk.BooleanVar(value=True)
        azw3_var = tk.BooleanVar(value=True)
        tk.Label(dialog, text="Formats", bg=PANEL, fg=TEXT).pack(anchor="w", padx=22, pady=(18, 4))
        tk.Checkbutton(dialog, text="EPUB", variable=epub_var, bg=PANEL, fg=TEXT,
                       selectcolor=BACKGROUND, activebackground=PANEL, activeforeground=TEXT).pack(anchor="w", padx=22)
        tk.Checkbutton(dialog, text="AZW3 for Kindle", variable=azw3_var, bg=PANEL, fg=TEXT,
                       selectcolor=BACKGROUND, activebackground=PANEL, activeforeground=TEXT).pack(anchor="w", padx=22)

        buttons = tk.Frame(dialog, bg=PANEL)
        buttons.pack(fill="x", padx=22, pady=20)
        tk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=(8, 0))

        def start():
            if not output_var.get().strip():
                messagebox.showerror("Choose an output folder", "Select where the converted files should be saved.", parent=dialog)
                return
            if not epub_var.get() and not azw3_var.get():
                messagebox.showerror("Choose a format", "Select EPUB, AZW3, or both.", parent=dialog)
                return
            options = (output_var.get().strip(), epub_var.get(), azw3_var.get())
            dialog.destroy()
            self._start_conversion(pdf_path, *options)

        tk.Button(buttons, text="Start conversion", command=start, bg=PURPLE, fg="white",
                  activebackground="#a46aff", relief="flat", padx=12, pady=6).pack(side="right")
        dialog.update_idletasks()
        dialog.geometry(f"+{self.root.winfo_rootx() + 100}+{self.root.winfo_rooty() + 100}")

    def _start_conversion(self, pdf_path, output_directory, create_epub, create_azw3):
        self.busy = True
        self.convert_button.configure(state="disabled")
        self.progress.configure(value=0)
        self.error_label.configure(text="")

        def report(percent, message):
            self.events.put(("progress", percent, message))

        def worker():
            try:
                result = convert_pdf(
                    pdf_path,
                    output_directory,
                    create_epub=create_epub,
                    create_azw3=create_azw3,
                    progress_callback=report,
                )
                self.events.put(("complete", result))
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _process_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "progress":
                    _, percent, message = event
                    self.progress.configure(value=percent)
                    self.status.configure(text=message, fg=MUTED)
                elif event[0] == "complete":
                    result = event[1]
                    paths = "\n".join(str(path) for path in result["paths"].values())
                    self.status.configure(text=f"Done. Saved:\n{paths}", fg="#a9edb0")
                    self.progress.configure(value=100)
                    self.busy = False
                    self.convert_button.configure(state="normal")
                elif event[0] == "error":
                    self.error_label.configure(text=event[1])
                    self.status.configure(text="Conversion failed.", fg=MUTED)
                    self.busy = False
                    self.convert_button.configure(state="normal")
        except queue.Empty:
            pass
        self.root.after(100, self._process_events)


def main():
    root = tk.Tk()
    KindleConverterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
