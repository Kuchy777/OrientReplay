import tkinter as tk
from ui.player import PlayerWindow

if __name__ == "__main__":
    root = tk.Tk()
    PlayerWindow(root)
    root.mainloop()