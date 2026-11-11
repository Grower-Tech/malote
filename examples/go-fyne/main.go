package main

import (
	"fmt"
	"os"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/app"
	"fyne.io/fyne/v2/widget"
)

func main() {
	if len(os.Args) > 1 && os.Args[1] == "--version" {
		fmt.Println("go-hello 0.1.0")
		return
	}
	a := app.New()
	w := a.NewWindow("Olá do malote")
	w.SetContent(widget.NewLabel("Olá do malote\nGo + Fyne"))
	w.Resize(fyne.NewSize(480, 240))
	w.ShowAndRun()
}
