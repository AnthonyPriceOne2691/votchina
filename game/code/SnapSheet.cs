using Godot;

namespace Votchina.Game;

/// <summary>
/// Лист снимков для владельца (пробы вида): середина каждого кадра — треть по ширине и высоте, в родном
/// разрешении, без растяжки, — сеткой по два в ряд, слева направо и сверху вниз в порядке файлов.
/// </summary>
public static class SnapSheet
{
    /// <summary>
    /// Как кадр покажет экран: оба снимка ужимаются до ширины экрана (Ланцош — приближение к ужатию macOS),
    /// копии ИМЯ.screen.png ложатся рядом, лист — середины в точках экрана, отличие — тем же счётом, что compare.
    /// </summary>
    public static int Screen(int width, string a, string b, string output)
    {
        string sa = Path.ChangeExtension(a, ".screen.png"), sb = Path.ChangeExtension(b, ".screen.png");
        foreach ((string from, string to) in new[] { (a, sa), (b, sb) })
        {
            Image? image = File.Exists(from) ? Image.LoadFromFile(from) : null;
            if (image is null || image.IsEmpty())
            {
                GD.PrintErr($"экран: не прочитан {from}");
                return 2;
            }
            image.Resize(width, (int)Math.Round((double)image.GetHeight() * width / image.GetWidth()), Image.Interpolation.Lanczos);
            image.SavePng(to);
        }
        int code = Run([sa, sb], output);
        return code != 0 ? code : SnapCompare.Run(sa, sb) == 2 ? 2 : 0;
    }

    public static int Run(IReadOnlyList<string> inputs, string output)
    {
        ArgumentNullException.ThrowIfNull(inputs);
        var images = new List<Image>();
        foreach (string path in inputs)
        {
            Image? image = File.Exists(path) ? Image.LoadFromFile(path) : null;
            if (image is null || image.IsEmpty())
            {
                GD.PrintErr($"лист: не прочитан {path}");
                return 2;
            }
            image.Convert(Image.Format.Rgb8);
            images.Add(image);
        }
        Vector2I size = images[0].GetSize();
        var cell = new Vector2I(size.X / 3, size.Y / 3);
        var from = new Rect2I((size - cell) / 2, cell);
        int columns = Math.Min(2, images.Count), rows = (images.Count + 1) / 2;
        const int Gap = 6;
        var sheet = Image.CreateEmpty(columns * cell.X + (columns - 1) * Gap, rows * cell.Y + (rows - 1) * Gap, false, Image.Format.Rgb8);
        sheet.Fill(Colors.White);
        for (int i = 0; i < images.Count; i++)
        {
            if (images[i].GetSize() != size)
            {
                GD.PrintErr($"лист: размер {inputs[i]} не как у первого");
                return 2;
            }
            sheet.BlitRect(images[i], from, new Vector2I(i % 2 * (cell.X + Gap), i / 2 * (cell.Y + Gap)));
        }
        if (sheet.SavePng(output) != Error.Ok)
        {
            GD.PrintErr($"лист: не записан {output}");
            return 2;
        }
        GD.Print($"лист: {output}, {sheet.GetWidth()}×{sheet.GetHeight()}, снимков {images.Count}");
        return 0;
    }
}
