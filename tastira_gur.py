"""Tastira GUR: scrivere il romagnolo con combinazioni di due tasti (Windows)."""
import ctypes
import json
import os
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from pynput import keyboard, mouse

# Ogni gruppo: tasto iniziale -> (secondi tasti, risultati)
GRUPPI = {
    "$": ("aAeEiIoOuU", "ãÃẽẼĩĨõÕũŨ"),
    "-": ("eEiIoOuU", "ēĒīĪōŌūŪ"),
    ":": ("aAeEoO", "äÄëËöÖ"),
    "<": ("eEoO", "êÊôÔ"),
    ",": ("eEoOcCgG", "éÉóÓćĆǵǴ"),
    ".": ("sSzZ", "ṣṢẓẒ"),
}
PREDEFINITE = {p + k: r for p, (ks, rs) in GRUPPI.items() for k, r in zip(ks, rs)}
FILE = Path(os.getenv("APPDATA", Path.home())) / "TastiraGUR" / "combinazioni.json"

K = keyboard.Key
CTRL = {K.ctrl, K.ctrl_l, K.ctrl_r}
ALT = {K.alt, K.alt_l, K.cmd, K.cmd_r}
MODIFICATORI = CTRL | ALT | {K.alt_r, K.alt_gr, K.shift, K.shift_r, K.caps_lock}


def carica():
    if not FILE.exists():
        return dict(PREDEFINITE)
    try:
        return dict(json.loads(FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        FILE.replace(FILE.with_suffix(".bak"))  # conserva il file rovinato
        return dict(PREDEFINITE)


def salva(combinazioni):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(combinazioni, ensure_ascii=False, indent=2), encoding="utf-8")


class Motore:
    """Ricorda solo l'ultimo carattere digitato e sostituisce le coppie note."""

    def __init__(self, combinazioni):
        self.combinazioni = combinazioni
        self.attivo = True
        self.in_pausa = False  # vero quando si scrive nella nostra finestra
        self.premuti = set()
        self.azzera()
        self.tastiera = keyboard.Controller()

    def azzera(self, *_):
        self.precedente = ""
        self.annullabile = ""

    def premuto(self, tasto, iniettato=False):
        if iniettato:  # ignora i tasti generati dal programma stesso
            return
        if tasto in MODIFICATORI:
            self.premuti.add(tasto)
            return
        if not self.attivo or self.in_pausa:
            self.azzera()
            return
        # Backspace subito dopo una sostituzione: ripristina i due caratteri
        if tasto == K.backspace and self.annullabile:
            originale = self.annullabile
            self.azzera()
            time.sleep(0.02)
            self.tastiera.type(originale)
            return
        carattere = getattr(tasto, "char", None)
        alt_gr = K.alt_gr in self.premuti
        scorciatoia = not alt_gr and self.premuti & (CTRL | ALT)
        if not carattere or scorciatoia:
            self.azzera()
            return
        coppia = self.precedente + carattere
        nuovo = self.combinazioni.get(coppia)
        self.azzera()
        if nuovo:
            time.sleep(0.02)  # lascia arrivare il secondo tasto al programma
            for _ in range(2):
                self.tastiera.tap(K.backspace)
            self.tastiera.type(nuovo)
            self.annullabile = coppia
        else:
            self.precedente = carattere

    def rilasciato(self, tasto, iniettato=False):
        if not iniettato:
            self.premuti.discard(tasto)

    def clic(self, x, y, pulsante, giu, iniettato=False):
        self.azzera()

    def avvia(self):
        keyboard.Listener(on_press=self.premuto, on_release=self.rilasciato).start()
        mouse.Listener(on_click=self.clic).start()


class Finestra:
    def __init__(self, root, motore):
        self.root, self.motore = root, motore
        root.title("Tastira GUR")
        root.geometry("420x520")
        self.attivo = tk.BooleanVar(value=True)
        ttk.Checkbutton(root, text="Sostituzione attiva", variable=self.attivo,
                        command=lambda: setattr(motore, "attivo", self.attivo.get())).pack(pady=8)
        self.tabella = ttk.Treeview(root, columns=("comb", "car"), show="headings")
        self.tabella.heading("comb", text="Combinazione")
        self.tabella.heading("car", text="Carattere")
        self.tabella.pack(fill="both", expand=True, padx=8)
        self.tabella.bind("<<TreeviewSelect>>", self.seleziona)

        riga = ttk.Frame(root)
        riga.pack(pady=8)
        self.comb, self.car = tk.StringVar(), tk.StringVar()
        for testo, variabile in (("Tasti", self.comb), ("Risultato", self.car)):
            ttk.Label(riga, text=testo).pack(side="left", padx=4)
            ttk.Entry(riga, textvariable=variabile, width=6).pack(side="left")

        pulsanti = ttk.Frame(root)
        pulsanti.pack(pady=(0, 8))
        for testo, azione in (("Aggiungi / modifica", self.aggiungi),
                              ("Elimina", self.elimina),
                              ("Ripristina predefinite", self.ripristina)):
            ttk.Button(pulsanti, text=testo, command=azione).pack(side="left", padx=3)
        ttk.Label(root, text="Riduci a icona per continuare a usarlo. Chiudi per uscire.").pack(pady=4)
        self.aggiorna()
        self.controlla_fuoco()

    def aggiorna(self):
        self.tabella.delete(*self.tabella.get_children())
        for comb, car in self.motore.combinazioni.items():
            self.tabella.insert("", "end", values=(comb, car))

    def seleziona(self, _evento):
        scelta = self.tabella.selection()
        if scelta:
            comb, car = self.tabella.item(scelta[0], "values")
            self.comb.set(comb)
            self.car.set(car)

    def aggiungi(self):
        comb, car = self.comb.get(), self.car.get()
        if len(comb) != 2 or " " in comb or not car:
            messagebox.showwarning("Controlla", "Servono 2 tasti (senza spazi) e un risultato.")
            return
        self.cambia({**self.motore.combinazioni, comb: car})

    def elimina(self):
        nuove = dict(self.motore.combinazioni)
        nuove.pop(self.comb.get(), None)
        self.cambia(nuove)

    def ripristina(self):
        if messagebox.askyesno("Conferma", "Perdere le tue personalizzazioni?"):
            self.cambia(dict(PREDEFINITE))

    def cambia(self, nuove):
        self.motore.combinazioni = nuove
        salva(nuove)
        self.aggiorna()

    def controlla_fuoco(self):
        try:
            self.motore.in_pausa = self.root.focus_displayof() is not None
        except KeyError:  # finestre interne di Tk
            self.motore.in_pausa = True
        self.root.after(150, self.controlla_fuoco)


def main():
    if sys.platform == "win32":  # impedisce di aprire due copie
        mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "TastiraGUR")
        if ctypes.windll.kernel32.GetLastError() == 183:
            return
    motore = Motore(carica())
    motore.avvia()
    root = tk.Tk()
    Finestra(root, motore)
    root.mainloop()


if __name__ == "__main__":
    main()
