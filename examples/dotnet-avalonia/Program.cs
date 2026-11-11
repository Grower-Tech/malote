using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Themes.Fluent;

class App : Application
{
    public override void Initialize() => Styles.Add(new FluentTheme());

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
            desktop.MainWindow = new Window
            {
                Title = "Olá do malote",
                Width = 480,
                Height = 240,
                Content = new TextBlock { Text = "Olá do malote\n.NET + Avalonia", FontSize = 24, Margin = new Thickness(24) },
            };
        base.OnFrameworkInitializationCompleted();
    }
}

static class Program
{
    public static int Main(string[] args)
    {
        if (args.Length > 0 && args[0] == "--version")
        {
            System.Console.WriteLine("dotnet-hello 0.1.0");
            return 0;
        }
        return AppBuilder.Configure<App>().UsePlatformDetect().WithInterFont().StartWithClassicDesktopLifetime(args);
    }
}
