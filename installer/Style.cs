using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Windows.Forms;

// Вид окна Jarvis: цвета и формы те же, что в desktop_theme.py и desktop_core_view.py.
internal static class Theme
{
    public static readonly Color Surface = Color.FromArgb(10,12,15), Field = Color.FromArgb(21,24,29), Control = Color.FromArgb(32,36,42),
        Hover = Color.FromArgb(43,48,56), Border = Color.FromArgb(52,57,65), Ink = Color.FromArgb(243,245,248),
        Secondary = Color.FromArgb(199,203,210), Muted = Color.FromArgb(152,159,169), Accent = Color.FromArgb(146,201,255);

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);
    [DllImport("user32.dll")] static extern bool SystemParametersInfo(uint action, uint a, out int value, uint b);

    public static Font Text(float size) { return new Font("Segoe UI",size); }
    public static Font Medium(float size) { return new Font("Segoe UI Semibold",size); }

    public static void DarkTitle(Form form)
    {
        int on = 1, caption = Surface.R | Surface.G << 8 | Surface.B << 16;
        try {
            DwmSetWindowAttribute(form.Handle,20,ref on,4);
            DwmSetWindowAttribute(form.Handle,35,ref caption,4); // Windows 11, более старые пропускают
        } catch (Exception) { }
    }

    // Человек отключил анимацию в Windows — сфера стоит на месте.
    public static bool Motion() { int on; return !SystemParametersInfo(0x1042,0,out on,0) || on != 0; }

    public static GraphicsPath Round(RectangleF r, float radius)
    {
        float d = Math.Min(radius*2,Math.Min(r.Width,r.Height));
        var path = new GraphicsPath();
        path.AddArc(r.X,r.Y,d,d,180,90);
        path.AddArc(r.Right-d,r.Y,d,d,270,90);
        path.AddArc(r.Right-d,r.Bottom-d,d,d,0,90);
        path.AddArc(r.X,r.Bottom-d,d,d,90,90);
        path.CloseFigure();
        return path;
    }

    public static void Fill(Graphics g, RectangleF r, float radius, Color fill, Color line, float width)
    {
        g.SmoothingMode = SmoothingMode.AntiAlias;
        r.Inflate(-.5f*Math.Max(1,width),-.5f*Math.Max(1,width));
        using (var path = Round(r,radius)) {
            using (var brush = new SolidBrush(fill)) g.FillPath(brush,path);
            if (width > 0) using (var pen = new Pen(line,width)) g.DrawPath(pen,path);
        }
    }

    public static void Centered(Graphics g, string text, Font font, Rectangle r, Color color)
    {
        TextRenderer.DrawText(g,text,font,r,color,TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix);
    }
}

// Значок Jarvis ровно в пикселях экрана: берётся ближайший больший рисунок из файла значка.
internal sealed class Brand : Control
{
    static readonly byte[] file = Read();
    public Brand() { SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer,true); }

    static byte[] Read()
    {
        using (var stream = typeof(Brand).Assembly.GetManifestResourceStream("Jarvis.ico"))
        using (var copy = new System.IO.MemoryStream()) { stream.CopyTo(copy); return copy.ToArray(); }
    }

    static Image Tile(int side)
    {
        int best = -1, bestSize = 0;
        for (int i = 0; i < BitConverter.ToUInt16(file,4); i++)
        {
            int at = 6+16*i, size = file[at] == 0 ? 256 : file[at];
            if (best < 0 || (size >= side && (bestSize < side || size < bestSize))) { best = at; bestSize = size; }
        }
        return Image.FromStream(new System.IO.MemoryStream(file,BitConverter.ToInt32(file,best+12),BitConverter.ToInt32(file,best+8)));
    }

    public static void Draw(Graphics g, Rectangle place)
    {
        using (var tile = Tile(place.Height))
        {
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            g.DrawImage(tile,place);
        }
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        e.Graphics.Clear(Theme.Surface);
        Draw(e.Graphics,ClientRectangle);
    }
}

// Подпись авторов: ники и роли по сторонам от тонкой черты.
internal sealed class Founders : Control
{
    public Founders() { SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer,true); }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.Clear(Theme.Surface);
        g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
        float k = Height/38f, right = Width-128*k;
        Person(g,k,right-14*k,"@tonnelbusiness","Founder",StringAlignment.Far);
        using (var line = new Pen(Theme.Border,1)) g.DrawLine(line,right,7*k,right,31*k);
        Person(g,k,right+14*k,"@ibodullosafarovv","Co-founder",StringAlignment.Near);
    }

    static void Person(Graphics g, float k, float x, string name, string role, StringAlignment side)
    {
        using (var medium = new Font("Segoe UI Semibold",12f*k,GraphicsUnit.Pixel))
        using (var small = new Font("Segoe UI",10.5f*k,GraphicsUnit.Pixel))
        using (var ink = new SolidBrush(Theme.Ink))
        using (var muted = new SolidBrush(Theme.Muted))
        using (var format = new StringFormat(StringFormat.GenericTypographic) { Alignment = side })
        {
            g.DrawString(name,medium,ink,x,3*k,format);
            g.DrawString(role,small,muted,x,19*k,format);
        }
    }
}

internal sealed class RoundButton : Button
{
    readonly bool primary;
    bool over;
    public RoundButton(bool primary)
    {
        this.primary = primary;
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw,true);
        Font = Theme.Medium(primary ? 11 : 10);
        Cursor = Cursors.Hand;
    }
    protected override void OnMouseEnter(EventArgs e) { over = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { over = false; Invalidate(); base.OnMouseLeave(e); }

    protected override void OnPaint(PaintEventArgs e)
    {
        float k = e.Graphics.DpiX/96;
        Color fill = !Enabled ? Theme.Field : primary ? (over ? Color.FromArgb(218,231,247) : Theme.Ink) : over ? Theme.Hover : Theme.Control;
        e.Graphics.Clear(Theme.Surface);
        bool ring = Focused && ShowFocusCues;
        Theme.Fill(e.Graphics,ClientRectangle,10*k,fill,ring ? Theme.Accent : fill,ring ? 2*k : 0);
        Theme.Centered(e.Graphics,Text,Font,ClientRectangle,!Enabled ? Theme.Muted : primary ? Theme.Surface : Theme.Ink);
    }
}

internal sealed class Toggle : CheckBox
{
    public Toggle()
    {
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw,true);
        AutoSize = false;
        Font = Theme.Text(10.5f);
        Cursor = Cursors.Hand;
    }
    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        float k = g.DpiX/96, w = 38*k, h = 22*k, y = (Height-h)/2;
        g.Clear(Theme.Surface);
        var track = new RectangleF(Width-w-1,y,w,h);
        bool ring = Focused && ShowFocusCues;
        Theme.Fill(g,track,h/2,!Enabled ? Theme.Field : Checked ? Theme.Accent : Theme.Control,ring ? Theme.Ink : Theme.Border,ring ? 2*k : Checked && Enabled ? 0 : 1);
        float d = 14*k, x = Checked ? track.Right-d-4*k : track.X+4*k;
        using (var knob = new SolidBrush(!Enabled ? Theme.Border : Checked ? Theme.Surface : Theme.Muted)) g.FillEllipse(knob,x,y+(h-d)/2,d,d);
        TextRenderer.DrawText(g,Text,Font,new Rectangle(0,0,(int)(track.X-8*k),Height),Enabled ? Theme.Ink : Theme.Muted,
            TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
    }
}

internal sealed class FieldBox : Panel
{
    public readonly TextBox Input = new TextBox();
    public FieldBox()
    {
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw,true);
        Input.BorderStyle = BorderStyle.None;
        Input.BackColor = Theme.Field;
        Input.ForeColor = Theme.Ink;
        Input.Font = Theme.Text(10);
        Input.Enter += delegate { Invalidate(); };
        Input.Leave += delegate { Invalidate(); };
        Controls.Add(Input);
        Click += delegate { Input.Focus(); };
    }
    protected override void OnLayout(LayoutEventArgs e)
    {
        base.OnLayout(e);
        int pad = Height/3;
        Input.SetBounds(pad,(Height-Input.PreferredHeight)/2,Math.Max(10,Width-2*pad),Input.PreferredHeight);
    }
    protected override void OnPaint(PaintEventArgs e)
    {
        float k = e.Graphics.DpiX/96;
        e.Graphics.Clear(Theme.Surface);
        Theme.Fill(e.Graphics,ClientRectangle,10*k,Theme.Field,Input.Focused ? Theme.Accent : Theme.Border,k);
    }
}

internal sealed class ProgressLine : Control
{
    int value;
    public ProgressLine() { SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer,true); }
    public int Value { get { return value; } set { this.value = Math.Max(0,Math.Min(100,value)); Invalidate(); } }
    protected override void OnPaint(PaintEventArgs e)
    {
        e.Graphics.Clear(Theme.Surface);
        Theme.Fill(e.Graphics,ClientRectangle,Height/2f,Theme.Control,Theme.Control,0);
        if (value > 0) Theme.Fill(e.Graphics,new RectangleF(0,0,Math.Max(Height,Width*value/100f),Height),Height/2f,Theme.Accent,Theme.Accent,0);
    }
}

// Та же сфера из частиц, что в окне Jarvis: гофрированный тор, накопление света и дымка.
internal sealed class Orb : Control
{
    const int Count = 62000, Full = 186000;
    static float[] data; // по точке: основа, синус и косинус фазы для x, y, z, затем яркость
    static int[] palette;
    readonly Timer timer = new Timer {Interval = 40};
    readonly System.Diagnostics.Stopwatch clock = System.Diagnostics.Stopwatch.StartNew();
    double phase = 2.4, last;
    double speed = .3;
    public double Speed = .3;
    Bitmap frame;
    float[] light, small, blur;
    int[] pixels;

    public Orb()
    {
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.Opaque | ControlStyles.OptimizedDoubleBuffer,true);
        TabStop = false;
        timer.Tick += delegate { Advance(); };
        timer.Enabled = Theme.Motion();
    }

    void Advance()
    {
        double now = clock.Elapsed.TotalSeconds, step = Math.Min(.1,now-last);
        last = now;
        speed += (Speed-speed)*Math.Min(1,step*3);
        phase += speed*step;
        if (!Visible || FindForm() == null || FindForm().WindowState == FormWindowState.Minimized) return;
        Draw();
        Invalidate();
    }

    static double Normal(Random r) { return Math.Sqrt(-2*Math.Log(1-r.NextDouble()))*Math.Cos(2*Math.PI*r.NextDouble()); }

    static void Build()
    {
        var random = new Random(8413);
        var d = new float[Count*10];
        for (int i = 0; i < Count; i++) {
            double u = random.NextDouble()*2*Math.PI, v = (random.Next(94)+Normal(random)*.055)*2*Math.PI/94, grain = random.NextDouble();
            double radius = .69+.225*Math.Cos(v)+Normal(random)*(.0006+.037*Math.Pow(grain,12));
            double a = 2*u+2*v+.4*Math.Sin(3*u), b = 2*u+1.5*Math.Cos(v), cu = Math.Cos(u), su = Math.Sin(u);
            for (int part = 0; part < 3; part++) {
                double r = part == 0 ? radius : .08*(part == 1 ? Math.Cos(a) : Math.Sin(a));
                double z = part == 0 ? .41*Math.Sin(v) : .25*(part == 1 ? Math.Cos(b) : Math.Sin(b));
                double x = r*cu, y = r*.883*su+z*.47;
                d[i*10+part] = (float)(x*.866+y*.5);
                d[i*10+3+part] = (float)(y*.866-x*.5);
                d[i*10+6+part] = (float)(z*.883-r*.47*su);
            }
            d[i*10+9] = (float)(.6+grain*.5);
        }
        int[] stops = {0,3,13,28,56,90,154,255};
        int[,] c = {{10,12,15},{15,24,42},{32,66,117},{65,126,213},{110,185,251},{170,221,255},{222,241,255},{249,254,255}};
        palette = new int[256];
        for (int i = 0, s = 0; i < 256; i++) {
            while (i > stops[s+1]) s++;
            double t = (i-stops[s])/(double)(stops[s+1]-stops[s]);
            int p = 255;
            for (int k = 0; k < 3; k++) p = p << 8 | (int)(c[s,k]+(c[s+1,k]-c[s,k])*t);
            palette[i] = p;
        }
        data = d;
    }

    void Draw()
    {
        int w = Width, h = Height;
        if (w < 8 || h < 8) return;
        if (data == null) Build();
        if (frame == null || frame.Width != w || frame.Height != h) {
            if (frame != null) frame.Dispose();
            frame = new Bitmap(w,h,PixelFormat.Format32bppRgb);
            light = new float[w*h];
            pixels = new int[w*h];
        }
        Array.Clear(light,0,light.Length);
        float s = (float)Math.Sin(phase), c = (float)Math.Cos(phase);
        float size = Math.Min(w,h)*1.02f, scale = size*.418f, left = w/2f+size*.035f, top = h/2f-size*.035f;
        for (int i = 0; i < data.Length; i += 10) {
            int x = (int)((data[i]+data[i+1]*s+data[i+2]*c)*scale+left), y = (int)((data[i+3]+data[i+4]*s+data[i+5]*c)*scale+top);
            if (x < 0 || y < 0 || x >= w || y >= h) continue;
            float z = data[i+6]+data[i+7]*s+data[i+8]*c;
            light[y*w+x] += data[i+9]*(float)Math.Pow(Math.Max(.17f,.96f+z),1.8);
        }
        float gain = (float)Math.Min(7,Math.Pow(size/480,1.7))*12*Full/Count;
        int sw = (w+3)/4, sh = (h+3)/4;
        if (small == null || small.Length != sw*sh) { small = new float[sw*sh]; blur = new float[sw*sh]; }
        Array.Clear(small,0,small.Length);
        for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) {
            float v = Math.Min(255,light[y*w+x]*gain);
            light[y*w+x] = v;
            small[y/4*sw+x/4] += v/16;
        }
        for (int y = 0; y < sh; y++) for (int x = 0; x < sw; x++) {
            int l = Math.Max(0,x-1), r = Math.Min(sw-1,x+1), u = Math.Max(0,y-1)*sw, m = y*sw, b = Math.Min(sh-1,y+1)*sw;
            blur[m+x] = (small[u+l]+small[u+r]+small[b+l]+small[b+r]+2*(small[u+x]+small[b+x]+small[m+l]+small[m+r])+4*small[m+x])*(.36f/16);
        }
        for (int y = 0; y < h; y++) {
            float fy = Math.Max(0,(y-1.5f)/4);
            int y0 = Math.Min(sh-1,(int)fy), y1 = Math.Min(sh-1,y0+1);
            fy -= y0;
            for (int x = 0; x < w; x++) {
                float fx = Math.Max(0,(x-1.5f)/4);
                int x0 = Math.Min(sw-1,(int)fx), x1 = Math.Min(sw-1,x0+1);
                fx -= x0;
                float haze = (blur[y0*sw+x0]*(1-fx)+blur[y0*sw+x1]*fx)*(1-fy)+(blur[y1*sw+x0]*(1-fx)+blur[y1*sw+x1]*fx)*fy;
                pixels[y*w+x] = palette[(int)Math.Min(255,light[y*w+x]+haze)];
            }
        }
        var bits = frame.LockBits(new Rectangle(0,0,w,h),ImageLockMode.WriteOnly,PixelFormat.Format32bppRgb);
        Marshal.Copy(pixels,0,bits.Scan0,pixels.Length);
        frame.UnlockBits(bits);
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        if (frame == null || frame.Width != Width || frame.Height != Height) Draw();
        if (frame != null) e.Graphics.DrawImageUnscaled(frame,0,0);
    }
    protected override void Dispose(bool disposing) { if (disposing) timer.Dispose(); base.Dispose(disposing); }
}

// Сообщение в том же стиле вместо системного окна. Без второй кнопки — просто «Понятно».
internal sealed class Notice : Form
{
    static Rectangle Place(float k, float x, float y, float w, float h)
    {
        return new Rectangle((int)(x*k),(int)(y*k),(int)(w*k),(int)(h*k));
    }

    Notice(string text, string yes, string no)
    {
        Text = "Jarvis Core";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Font = Theme.Text(10.5f);
        AutoScaleMode = AutoScaleMode.None; // высота зависит от текста, поэтому масштаб экрана учитываем сами
        BackColor = Theme.Surface;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = false;
        float k;
        using (var g = Graphics.FromHwnd(IntPtr.Zero)) k = g.DpiX/96;
        float height = TextRenderer.MeasureText(text,Font,new Size((int)(410*k),0),TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix).Height/k+10;
        ClientSize = Place(k,0,0,476,height+(yes == null ? 56 : 116)).Size;
        Controls.Add(new Label {Text = text, ForeColor = Theme.Ink, UseMnemonic = false, Bounds = Place(k,28,28,424,height)});
        if (yes == null) { ControlBox = false; return; }
        var ok = new RoundButton(no == null) {Text = yes, DialogResult = DialogResult.Yes, Bounds = Place(k,no == null ? 308 : 156,height+48,140,40)};
        Controls.Add(ok);
        AcceptButton = CancelButton = ok;
        if (no == null) return;
        var cancel = new RoundButton(true) {Text = no, DialogResult = DialogResult.No, Bounds = Place(k,308,height+48,140,40)};
        Controls.Add(cancel);
        AcceptButton = CancelButton = cancel;
        ActiveControl = cancel; // случайный Enter ничего не удалит
    }
    protected override void OnHandleCreated(EventArgs e) { base.OnHandleCreated(e); Theme.DarkTitle(this); }

    static DialogResult Open(Notice form, IWin32Window owner)
    {
        form.StartPosition = owner == null ? FormStartPosition.CenterScreen : FormStartPosition.CenterParent;
        form.ShowInTaskbar = owner == null;
        using (form) return owner == null ? form.ShowDialog() : form.ShowDialog(owner);
    }
    public static void Say(IWin32Window owner, string text) { Open(new Notice(text,"Понятно",null),owner); }
    public static bool Ask(string text, string yes, string no) { return Open(new Notice(text,yes,no),null) == DialogResult.Yes; }

    // Долгая работа за окном с одной строкой текста
    public static void Wait(string text, Action work)
    {
        Exception error = null;
        var form = new Notice(text,null,null);
        form.Shown += delegate {
            new System.Threading.Thread(delegate() {
                try { work(); } catch (Exception e) { error = e; }
                form.BeginInvoke((Action)form.Close);
            }) {IsBackground = false}.Start();
        };
        Open(form,null);
        if (error != null) throw new System.IO.IOException(error.Message,error);
    }
}
