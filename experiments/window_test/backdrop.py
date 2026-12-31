"""A bright test pattern to put behind the window, so screenshots show no desktop contents."""
import ctypes
import tkinter as tk

ctypes.windll.user32.SetProcessDPIAware()
root = tk.Tk()
root.title("Window test backdrop")
root.overrideredirect(True)
root.attributes("-topmost", True)
w, h = root.winfo_screenwidth(), root.winfo_screenheight()
root.geometry(f"{w}x{h}+0+0")
canvas = tk.Canvas(root, highlightthickness=0)
canvas.pack(fill="both", expand=True)
colors = ["#e23b3b", "#f2b631", "#36b37e", "#2f7de1", "#8a4fd3", "#ffffff"]
for row, y in enumerate(range(0, h, 80)):
    for col, x in enumerate(range(0, w, 80)):
        canvas.create_rectangle(x, y, x + 80, y + 80, width=0, fill=colors[(row * 2 + col) % 6])
        canvas.create_text(x + 40, y + 40, text="Aa", font=("Segoe UI", 16, "bold"))
root.mainloop()
