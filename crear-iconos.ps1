# Genera los recursos de Windows con la diadema y la señal Wi-Fi.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Drawing,System.Drawing.Common,System.Drawing.Primitives,System.Runtime,System.ComponentModel.Primitives,System.Private.Windows.Core,System.Private.Windows.GdiPlus,System.Collections -TypeDefinition @"
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;

public static class IconPack {
    static Bitmap Render(Image logo, int size, bool tile, bool white) {
        int side = size*3;
        using (var stamp = new Bitmap(side,side)) {
            using(var g=Graphics.FromImage(stamp)) {
                g.SmoothingMode=SmoothingMode.AntiAlias;
                g.InterpolationMode=InterpolationMode.HighQualityBicubic;
                g.ScaleTransform(side/600f,side/600f);
                if(tile) {
                    using (var path=new GraphicsPath()) {
                        path.AddArc(9,9,264,264,180,90);
                        path.AddArc(327,9,264,264,270,90);
                        path.AddArc(327,327,264,264,0,90);
                        path.AddArc(9,327,264,264,90,90);
                        path.CloseFigure();
                        using(var brush=new LinearGradientBrush(new Point(0,9),new Point(0,591),Color.White,Color.FromArgb(224,226,231)))
                            g.FillPath(brush,path);
                    }
                }
                float ink=white ? 1f : 0f;
                // La máscara de transparencia sirve para ambos temas del sistema.
                using(var attr=new ImageAttributes()) {
                    var matrix=new ColorMatrix();
                    matrix.Matrix00=matrix.Matrix11=matrix.Matrix22=0;
                    matrix.Matrix40=matrix.Matrix41=matrix.Matrix42=ink;
                    attr.SetColorMatrix(matrix);
                    // Aprovechar el espacio de la bandeja y centrar el dibujo, incluido su margen transparente.
                    int margin = tile ? (size<=24 ? 6 : 46) : -32;
                    int width = 600-2*margin;
                    var bounds = new Rectangle(margin+2,margin-width/60,width,width);
                    g.DrawImage(logo,bounds,0,0,logo.Width,logo.Height,GraphicsUnit.Pixel,attr);
                }
            }
            Bitmap result=new Bitmap(size,size);
            using(var g=Graphics.FromImage(result)){
                g.InterpolationMode=InterpolationMode.HighQualityBicubic;
                g.PixelOffsetMode=PixelOffsetMode.Half;
                g.DrawImage(stamp,new Rectangle(0,0,size,size));
            }
            return result;
        }
    }
    public static void Build(string dir) {
        using(var logo=Image.FromFile(Path.Combine(dir,"logo-fuente.png"))) {
            if (!Image.IsAlphaPixelFormat(logo.PixelFormat) || logo.Width != logo.Height)
                throw new InvalidDataException("Usa un PNG cuadrado con fondo transparente.");
            foreach (bool white in new[]{true,false})
                using(var glyph=Render(logo,512,false,white))
                    glyph.Save(Path.Combine(dir,white?"ui/logo-white.png":"ui/logo-black.png"),ImageFormat.Png);
            int[] sizes={16,20,24,32,40,48,64,96,128,256};
            using(var output=new BinaryWriter(File.Create(Path.Combine(dir,"ui/OpenAirPlay.ico")))) {
                output.Write((ushort)0);output.Write((ushort)1);output.Write((ushort)sizes.Length);
                int offset=6+16*sizes.Length;
                foreach(int n in sizes) {
                    using(var img=Render(logo,n,true,false))
                    using(var buf=new MemoryStream()) {
                        img.Save(buf,ImageFormat.Png);
                        output.Write((byte)n);output.Write((byte)n);output.Write((short)0);
                        output.Write((short)1);output.Write((short)32);
                        output.Write((int)buf.Length);output.Write(offset);
                        long index=output.BaseStream.Position;
                        output.BaseStream.Position=offset;
                        output.Write(buf.ToArray());
                        output.BaseStream.Position=index;
                        offset+=(int)buf.Length;
                    }
                }
            }
        }
    }
}
"@
[IconPack]::Build($PSScriptRoot)
