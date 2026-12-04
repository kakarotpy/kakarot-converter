# Runtime conversion matrix

Generated from the registered implementations and runtime dependency status.

| Name | Category | Inputs | Outputs | Status | Test | Requirements |
|---|---|---|---|---|---|---|
| TTF to WOFF | Fonts | ttf | woff | available | passed | fontTools.ttLib |
| TTF to WOFF2 | Fonts | ttf | woff2 | available | passed | fontTools.ttLib, brotli |
| OTF to WOFF | Fonts | otf | woff | available | passed | fontTools.ttLib |
| OTF to WOFF2 | Fonts | otf | woff2 | available | passed | fontTools.ttLib, brotli |
| WOFF to TTF | Fonts | woff | ttf | available | passed | fontTools.ttLib |
| WOFF2 to TTF | Fonts | woff2 | ttf | available | passed | fontTools.ttLib, brotli |
| WOFF to OTF | Fonts | woff | otf | available | passed | fontTools.ttLib |
| WOFF2 to OTF | Fonts | woff2 | otf | available | passed | fontTools.ttLib, brotli |
| Font information and character map | Fonts | ttf, otf, woff, woff2 | json | available | passed | fontTools.ttLib |
| EPUB to PDF | Ebooks | epub | pdf | unavailable | skipped | ebook-convert |
| PDF to EPUB | Ebooks | pdf | epub | unavailable | skipped | ebook-convert |
| EPUB to DOCX | Ebooks | epub | docx | unavailable | skipped | ebook-convert |
| DOCX to EPUB | Ebooks | docx | epub | unavailable | skipped | ebook-convert |
| EPUB to MOBI | Ebooks | epub | mobi | unavailable | skipped | ebook-convert |
| MOBI to EPUB | Ebooks | mobi | epub | unavailable | skipped | ebook-convert |
| AZW3 to EPUB | Ebooks | azw3 | epub | unavailable | skipped | ebook-convert |
| EPUB to HTML bundle | Ebooks | epub | zip | available | passed | defusedxml |
| HTML to EPUB | Ebooks | html | epub | unavailable | skipped | ebook-convert |
| EPUB to TXT | Ebooks | epub | txt | unavailable | skipped | ebook-convert |
| TXT to EPUB | Ebooks | txt | epub | unavailable | skipped | ebook-convert |
| FB2 to EPUB | Ebooks | fb2 | epub | unavailable | skipped | ebook-convert |
| EPUB to FB2 | Ebooks | epub | fb2 | unavailable | skipped | ebook-convert |
| EPUB to AZW3 | Ebooks | epub | azw3 | unavailable | skipped | ebook-convert |
| EPUB to RTF | Ebooks | epub | rtf | unavailable | skipped | ebook-convert |
| RTF to EPUB | Ebooks | rtf | epub | unavailable | skipped | ebook-convert |
| Edit EPUB metadata | Ebooks | epub | epub | available | passed | defusedxml |
| Extract ebook cover | Ebooks | epub | jpg | available | passed | defusedxml, PIL |
| Extract EPUB chapter files | Ebooks | epub | zip | available | passed | defusedxml |
| Inspect ebook metadata | Ebooks | epub | json | available | passed | defusedxml |
| SVG to PNG | Vector graphics | svg | png | unavailable | skipped | cairosvg |
| SVG to JPG | Vector graphics | svg | jpg | unavailable | skipped | cairosvg |
| SVG to WEBP | Vector graphics | svg | webp | unavailable | skipped | cairosvg |
| SVG to PDF | Vector graphics | svg | pdf | unavailable | skipped | cairosvg |
| SVG minifier | Vector graphics | svg | svg | available | passed | defusedxml |
| SVG optimizer | Vector graphics | svg | svg | available | passed | defusedxml |
| SVG metadata inspector | Vector graphics | svg | json | available | passed | defusedxml |
| SVG to EPS | Vector graphics | svg | eps | unavailable | skipped | inkscape |
| EPS to SVG | Vector graphics | eps | svg | unavailable | skipped | inkscape, gs |
| EPS to PDF | Vector graphics | eps | pdf | unavailable | skipped | inkscape, gs |
| PDF to SVG | Vector graphics | pdf | svg | unavailable | skipped | inkscape |
| PS to PDF | Vector graphics | ps | pdf | unavailable | skipped | inkscape, gs |
| PDF to EPS | Vector graphics | pdf | eps | unavailable | skipped | inkscape |
| DXF to SVG | Vector graphics | dxf | svg | unavailable | skipped | inkscape |
| EMF to SVG | Vector graphics | emf | svg | unavailable | skipped | inkscape |
| WMF to SVG | Vector graphics | wmf | svg | unavailable | skipped | inkscape |
| SRT to VTT | Subtitles | srt | vtt | available | passed |  |
| VTT to SRT | Subtitles | vtt | srt | available | passed |  |
| SRT to SBV | Subtitles | srt | sbv | available | passed |  |
| SBV to SRT | Subtitles | sbv | srt | available | passed |  |
| ASS/SSA to SRT | Subtitles | ass, ssa | srt | available | passed |  |
| GeoJSON to KML | GIS | geojson, json | kml | available | passed |  |
| KML to GeoJSON | GIS | kml | geojson | available | passed |  |
| CSV to SQLite | Databases | csv | sqlite | available | passed |  |
| JSON to SQLite | Databases | json | sqlite | available | passed |  |
| SQLite table to CSV | Databases | sqlite | csv | available | passed |  |
| SQLite to JSON | Databases | sqlite | json | available | passed |  |
| SQLite to SQL | Databases | sqlite | sql | available | passed |  |
| SQLite schema inspector | Databases | sqlite | json | available | passed |  |
| SQL dump to SQLite | Databases | sql | sqlite | available | passed |  |
| XLSX to SQLite | Databases | xlsx | sqlite | available | passed | openpyxl |
| SQLite to XLSX | Databases | sqlite | xlsx | available | passed | openpyxl |
| CSV to JSON data | Scientific data | csv | json | available | passed |  |
| JSON to CSV data | Scientific data | json | csv | available | passed |  |
| JSON to YAML | Developer tools | json | yaml | available | passed | yaml |
| YAML to JSON | Developer tools | yaml, yml | json | available | passed | yaml |
| JSON to XML | Developer tools | json | xml | available | passed |  |
| XML to JSON | Developer tools | xml | json | available | passed | defusedxml |
| URL encode | Developer tools | txt | txt | available | passed |  |
| URL decode | Developer tools | txt | txt | available | passed |  |
| HTML entity encode | Developer tools | txt, html | txt | available | passed |  |
| HTML entity decode | Developer tools | txt, html | txt | available | passed |  |
| HTML to Markdown | Developer tools | html, htm | md | available | passed |  |
| Markdown to HTML | Developer tools | md, markdown | html | available | passed | markdown |
| CSS minifier | Developer tools | css | css | unavailable | skipped | tinycss2 |
| CSS beautifier | Developer tools | css | css | unavailable | skipped | tinycss2 |
| Line ending converter | Developer tools | txt, md, csv, json, xml, html, css, lua | txt | available | passed |  |
| Text encoding inspector | Developer tools | txt, md, csv, json, xml, html, css, unknown, lua | json | available | passed |  |
| HEX to RGB | Color tools | txt | json | available | passed |  |
| HEX to HSL | Color tools | txt | json | available | passed |  |
| HEX to CMYK | Color tools | txt | json | available | passed |  |
| Color contrast analyzer | Color tools | txt | json | available | passed |  |
| EML to text | Contacts and calendars | eml | txt | available | passed |  |
| VCF to JSON | Contacts and calendars | vcf | json | available | passed |  |
| VCF to CSV | Contacts and calendars | vcf | csv | available | passed |  |
| CSV to VCF | Contacts and calendars | csv | vcf | available | passed |  |
| ICS events to JSON | Contacts and calendars | ics | json | available | passed |  |
| Inspect audio/video metadata | Media | mp3, wav, flac, ogg, opus, aac, m4a, aiff, mp4, mkv, mov, avi, webm | json | unavailable | skipped | ffprobe |
| OBJ to STL | 3D models | obj | stl | unavailable | skipped | trimesh |
| STL to OBJ | 3D models | stl | obj | unavailable | skipped | trimesh |
| OBJ to GLB | 3D models | obj | glb | unavailable | skipped | trimesh |
| GLB to OBJ | 3D models | glb | obj | unavailable | skipped | trimesh |
| PLY to OBJ | 3D models | ply | obj | unavailable | skipped | trimesh |
| OBJ to PLY | 3D models | obj | ply | unavailable | skipped | trimesh |
| STL to PLY | 3D models | stl | ply | unavailable | skipped | trimesh |
| PLY to STL | 3D models | ply | stl | unavailable | skipped | trimesh |
| OFF to OBJ | 3D models | off | obj | unavailable | skipped | trimesh |
| OBJ to OFF | 3D models | obj | off | unavailable | skipped | trimesh |
| GLTF to GLB | 3D models | gltf | glb | unavailable | skipped | trimesh |
| GLB to GLTF | 3D models | glb | gltf | unavailable | skipped | trimesh |
| Inspect mesh statistics | 3D models | obj, stl, ply, off, glb, gltf | json | unavailable | skipped | trimesh |
| CSV to Parquet | Scientific data | csv | parquet | unavailable | skipped | pyarrow |
| Parquet to CSV | Scientific data | parquet | csv | unavailable | skipped | pyarrow |
| JSON to Parquet | Scientific data | json | parquet | unavailable | skipped | pandas, pyarrow |
| Parquet to JSON | Scientific data | parquet | json | unavailable | skipped | pyarrow |
| CSV to Feather | Scientific data | csv | feather | unavailable | skipped | pyarrow |
| Feather to CSV | Scientific data | feather | csv | unavailable | skipped | pyarrow |
| NPY array to CSV | Scientific data | npy | csv | unavailable | skipped | numpy |
| NPZ array to CSV | Scientific data | npz | csv | unavailable | skipped | numpy |
| Numeric CSV to NPY | Scientific data | csv | npy | unavailable | skipped | numpy |
| MAT matrix to CSV | Scientific data | mat | csv | unavailable | skipped | scipy, numpy |
| NetCDF variable to CSV | Scientific data | netcdf | csv | unavailable | skipped | netCDF4, numpy |
| NetCDF variable to JSON | Scientific data | netcdf | json | unavailable | skipped | netCDF4, numpy |
| Preview CSV dataset | Scientific data | csv | json | available | passed |  |
| Preview JSON dataset | Scientific data | json | json | available | passed |  |
| Inspect NPY dataset schema | Scientific data | npy | json | unavailable | skipped | numpy |
| Inspect NPZ dataset schema | Scientific data | npz | json | unavailable | skipped | numpy |
| Inspect FITS headers | Scientific data | fits | json | unavailable | skipped | astropy |
| Inspect HDF5 structure | Scientific data | hdf5 | json | unavailable | skipped | h5py |
| Inspect NetCDF schema | Scientific data | netcdf | json | unavailable | skipped | netCDF4 |
| RGB to HEX | Color tools | txt, json | json | available | passed |  |
| RGB to HSL | Color tools | txt, json | json | available | passed |  |
| HSL to RGB | Color tools | txt, json | json | available | passed |  |
| CMYK to HEX | Color tools | txt, json | json | available | passed |  |
| RGB to CMYK | Color tools | txt, json | json | available | passed |  |
| CMYK to RGB | Color tools | txt, json | json | available | passed |  |
| LAB to RGB | Color tools | txt, json | json | available | passed |  |
| RGB to LAB | Color tools | txt, json | json | available | passed |  |
| HSV to RGB | Color tools | txt, json | json | available | passed |  |
| RGB to HSV | Color tools | txt, json | json | available | passed |  |
| CSS-COLOR to HEX | Color tools | txt, json | json | available | passed |  |
| RGBA to HEX | Color tools | txt, json | json | available | passed |  |
| HSLA to RGB | Color tools | txt, json | json | available | passed |  |
| Color format inspector | Color tools | txt, json | json | available | passed |  |
| Color palette generator | Color tools | txt, json | json | available | passed |  |
| Gradient CSS generator | Color tools | txt, json | css | available | passed |  |
| Extract image palette | Color tools | png, jpg, webp, gif, bmp, tiff | json | available | passed | PIL |
| GPX to GEOJSON | GIS | gpx | geojson | available | passed | defusedxml |
| GEOJSON to GPX | GIS | geojson | gpx | available | passed | defusedxml |
| KML to GPX | GIS | kml | gpx | available | passed | defusedxml |
| GPX to KML | GIS | gpx | kml | available | passed | defusedxml |
| GEOJSON to CSV | GIS | geojson | csv | available | passed | defusedxml |
| CSV to GEOJSON | GIS | csv | geojson | available | passed | defusedxml |
| WKT to GEOJSON | GIS | wkt | geojson | unavailable | skipped | shapely |
| GEOJSON to WKT | GIS | geojson | wkt | unavailable | skipped | shapely |
| Geometry validator | GIS | geojson | json | unavailable | skipped | shapely |
| GIS metadata and CRS inspector | GIS | geojson | json | available | passed |  |
| Coordinate format converter | GIS | json | json | available | passed |  |
| SHP to GEOJSON | GIS | shpzip | geojson | unavailable | skipped | fiona |
| GEOJSON to SHP | GIS | geojson | zip | unavailable | skipped | fiona |
| GPKG to GEOJSON | GIS | gpkg | geojson | unavailable | skipped | fiona |
| GEOJSON to GPKG | GIS | geojson | gpkg | unavailable | skipped | fiona |
| MBOX to EML | Contacts and calendars | mbox | zip | available | passed |  |
| EML to MBOX | Contacts and calendars | eml | mbox | available | passed |  |
| JSON to VCF | Contacts and calendars | json | vcf | available | passed |  |
| ICS to CSV | Contacts and calendars | ics | csv | available | passed |  |
| CSV to ICS | Contacts and calendars | csv | ics | available | passed |  |
| JSON to ICS | Contacts and calendars | json | ics | available | passed |  |
| Email metadata inspector | Contacts and calendars | eml | json | available | passed |  |
| Contact information inspector | Contacts and calendars | vcf | json | available | passed |  |
| Calendar event inspector | Contacts and calendars | ics | json | available | passed |  |
| JSON to TypeScript definitions | Developer tools | json | ts | available | passed |  |
| XML formatter | Developer tools | xml | xml | available | passed | defusedxml |
| XML minifier | Developer tools | xml | xml | available | passed | defusedxml |
| Text encoding converter | Developer tools | txt, csv, md, html, xml, json, lua, unknown | txt | available | passed |  |
| JavaScript minifier | Developer tools | txt, js | js | unavailable | skipped | rjsmin |
| JavaScript beautifier | Developer tools | txt, js | js | unavailable | skipped | jsbeautifier |
| SQL formatter | Developer tools | sql, txt | sql | unavailable | skipped | sqlparse |
| SQL minifier | Developer tools | sql, txt | sql | unavailable | skipped | sqlparse |
| HTML text to PDF | Developer tools | html | pdf | available | passed | reportlab |
| Markdown text to PDF | Developer tools | md | pdf | available | passed | reportlab, markdown |
| Lua to Python (supported subset) | Developer tools | lua, txt | py | available | passed |  |
| Lua to JavaScript (supported subset) | Developer tools | lua, txt | js | available | passed |  |
| Lua data table to JSON | Developer tools | lua, txt | json | available | passed |  |
| SSA to SRT | Subtitles | ass | srt | available | passed |  |
| SRT to ASS | Subtitles | srt | ass | available | passed |  |
| TTML to SRT | Subtitles | ttml | srt | available | passed | defusedxml |
| SRT timestamp adjustment | Subtitles | srt | srt | available | passed |  |
| Subtitle encoding conversion | Subtitles | srt | srt | available | passed |  |
| Subtitle synchronization offset | Subtitles | srt | srt | available | passed |  |
| Subtitle format validator | Subtitles | srt, vtt, ass, sbv, ttml | json | available | passed | defusedxml |
| Subtitle information inspector | Subtitles | srt, vtt, ass, sbv, ttml | json | available | passed | defusedxml |
| SQLITE to PARQUET | Databases | sqlite | parquet | unavailable | skipped | pyarrow |
| PARQUET to SQLITE | Databases | parquet | sqlite | unavailable | skipped | pyarrow |
| SQL dump inspector | Databases | sql | json | available | passed |  |
| TTF to OTF | Fonts | ttf | otf | available | passed | fontTools |
| OTF to TTF | Fonts | otf | ttf | available | passed | fontTools |
| Font preview | Fonts | ttf, otf, woff, woff2 | svg | available | passed | fontTools |
| Font glyph preview | Fonts | ttf, otf, woff, woff2 | svg | available | passed | fontTools |
| TGA to PNG | Game assets | tga | png | available | passed | PIL |
| DDS to PNG | Game assets | dds | png | available | passed | PIL |
| PNG to TGA | Game assets | png | tga | available | passed | PIL |
| PNG to DDS | Game assets | png | dds | available | passed | PIL |
| BMP to PNG | Game assets | bmp | png | available | passed | PIL |
| Texture metadata inspector | Game assets | png, dds, tga, bmp, jpg, webp | json | available | passed | PIL |
| WAV to OGG | Game assets | wav | ogg | unavailable | skipped | ffmpeg |
| OGG to WAV | Game assets | ogg | wav | unavailable | skipped | ffmpeg |
| FLAC to WAV | Game assets | flac | wav | unavailable | skipped | ffmpeg |
| WAV to FLAC | Game assets | wav | flac | unavailable | skipped | ffmpeg |
| 3D model preview | 3D models | obj, stl, ply, off, glb, gltf | png | unavailable | skipped | trimesh, numpy |
| 3D model thumbnail generator | 3D models | obj, stl, ply, off, glb, gltf | png | unavailable | skipped | trimesh, numpy |
| DAE to GLB | 3D models | dae | glb | unavailable | skipped | trimesh, collada |
| SVG to DXF | Vector graphics | svg | dxf | available | passed | defusedxml |
| Dataset schema inspector | Scientific data | csv | json | available | passed |  |
| Column type analyzer | Scientific data | csv | json | available | passed |  |
| Dataset sampling and preview | Scientific data | csv | json | available | passed |  |
| Parquet schema and preview | Scientific data | parquet | json | unavailable | skipped | pyarrow |
| Feather schema and preview | Scientific data | feather | json | unavailable | skipped | pyarrow |
| GeoTIFF to TIFF | GIS | tiff | tiff | unavailable | skipped | rasterio |

## Existing tools

- Image converter (Image tools): available
- Images to PDF (PDF tools): available
- Merge PDF (PDF tools): available
- PDF page tools (PDF tools): available
- PDF to text (PDF tools): available
- PDF metadata (PDF tools): available
- Document converter (Document converters): available
- Spreadsheet converter (Spreadsheet tools): available
- Create ZIP (Archive tools): available
- Create TAR archive (Archive tools): available
- Inspect archive (Archive tools): available
- Extract archive safely (Archive tools): available
- Audio and video converter (Media tools): unavailable
- Text utilities (Text & data): available
- File checksum (Text & data): available
- TTF to WOFF (Fonts): available
- TTF to WOFF2 (Fonts): available
- OTF to WOFF (Fonts): available
- OTF to WOFF2 (Fonts): available
- WOFF to TTF (Fonts): available
- WOFF2 to TTF (Fonts): available
- WOFF to OTF (Fonts): available
- WOFF2 to OTF (Fonts): available
- Font information and character map (Fonts): available
- EPUB to PDF (Ebooks): unavailable
- PDF to EPUB (Ebooks): unavailable
- EPUB to DOCX (Ebooks): unavailable
- DOCX to EPUB (Ebooks): unavailable
- EPUB to MOBI (Ebooks): unavailable
- MOBI to EPUB (Ebooks): unavailable
- AZW3 to EPUB (Ebooks): unavailable
- EPUB to HTML bundle (Ebooks): available
- HTML to EPUB (Ebooks): unavailable
- EPUB to TXT (Ebooks): unavailable
- TXT to EPUB (Ebooks): unavailable
- FB2 to EPUB (Ebooks): unavailable
- EPUB to FB2 (Ebooks): unavailable
- EPUB to AZW3 (Ebooks): unavailable
- EPUB to RTF (Ebooks): unavailable
- RTF to EPUB (Ebooks): unavailable
- Edit EPUB metadata (Ebooks): available
- Extract ebook cover (Ebooks): available
- Extract EPUB chapter files (Ebooks): available
- Inspect ebook metadata (Ebooks): available
- SVG to PNG (Vector graphics): unavailable
- SVG to JPG (Vector graphics): unavailable
- SVG to WEBP (Vector graphics): unavailable
- SVG to PDF (Vector graphics): unavailable
- SVG minifier (Vector graphics): available
- SVG optimizer (Vector graphics): available
- SVG metadata inspector (Vector graphics): available
- SVG to EPS (Vector graphics): unavailable
- EPS to SVG (Vector graphics): unavailable
- EPS to PDF (Vector graphics): unavailable
- PDF to SVG (Vector graphics): unavailable
- PS to PDF (Vector graphics): unavailable
- PDF to EPS (Vector graphics): unavailable
- DXF to SVG (Vector graphics): unavailable
- EMF to SVG (Vector graphics): unavailable
- WMF to SVG (Vector graphics): unavailable
- SRT to VTT (Subtitles): available
- VTT to SRT (Subtitles): available
- SRT to SBV (Subtitles): available
- SBV to SRT (Subtitles): available
- ASS/SSA to SRT (Subtitles): available
- GeoJSON to KML (GIS): available
- KML to GeoJSON (GIS): available
- CSV to SQLite (Databases): available
- JSON to SQLite (Databases): available
- SQLite table to CSV (Databases): available
- SQLite to JSON (Databases): available
- SQLite to SQL (Databases): available
- SQLite schema inspector (Databases): available
- SQL dump to SQLite (Databases): available
- XLSX to SQLite (Databases): available
- SQLite to XLSX (Databases): available
- CSV to JSON data (Scientific data): available
- JSON to CSV data (Scientific data): available
- JSON to YAML (Developer tools): available
- YAML to JSON (Developer tools): available
- JSON to XML (Developer tools): available
- XML to JSON (Developer tools): available
- URL encode (Developer tools): available
- URL decode (Developer tools): available
- HTML entity encode (Developer tools): available
- HTML entity decode (Developer tools): available
- HTML to Markdown (Developer tools): available
- Markdown to HTML (Developer tools): available
- CSS minifier (Developer tools): unavailable
- CSS beautifier (Developer tools): unavailable
- Line ending converter (Developer tools): available
- Text encoding inspector (Developer tools): available
- HEX to RGB (Color tools): available
- HEX to HSL (Color tools): available
- HEX to CMYK (Color tools): available
- Color contrast analyzer (Color tools): available
- EML to text (Contacts and calendars): available
- VCF to JSON (Contacts and calendars): available
- VCF to CSV (Contacts and calendars): available
- CSV to VCF (Contacts and calendars): available
- ICS events to JSON (Contacts and calendars): available
- Inspect audio/video metadata (Media): unavailable
- OBJ to STL (3D models): unavailable
- STL to OBJ (3D models): unavailable
- OBJ to GLB (3D models): unavailable
- GLB to OBJ (3D models): unavailable
- PLY to OBJ (3D models): unavailable
- OBJ to PLY (3D models): unavailable
- STL to PLY (3D models): unavailable
- PLY to STL (3D models): unavailable
- OFF to OBJ (3D models): unavailable
- OBJ to OFF (3D models): unavailable
- GLTF to GLB (3D models): unavailable
- GLB to GLTF (3D models): unavailable
- Inspect mesh statistics (3D models): unavailable
- CSV to Parquet (Scientific data): unavailable
- Parquet to CSV (Scientific data): unavailable
- JSON to Parquet (Scientific data): unavailable
- Parquet to JSON (Scientific data): unavailable
- CSV to Feather (Scientific data): unavailable
- Feather to CSV (Scientific data): unavailable
- NPY array to CSV (Scientific data): unavailable
- NPZ array to CSV (Scientific data): unavailable
- Numeric CSV to NPY (Scientific data): unavailable
- MAT matrix to CSV (Scientific data): unavailable
- NetCDF variable to CSV (Scientific data): unavailable
- NetCDF variable to JSON (Scientific data): unavailable
- Preview CSV dataset (Scientific data): available
- Preview JSON dataset (Scientific data): available
- Inspect NPY dataset schema (Scientific data): unavailable
- Inspect NPZ dataset schema (Scientific data): unavailable
- Inspect FITS headers (Scientific data): unavailable
- Inspect HDF5 structure (Scientific data): unavailable
- Inspect NetCDF schema (Scientific data): unavailable
- RGB to HEX (Color tools): available
- RGB to HSL (Color tools): available
- HSL to RGB (Color tools): available
- CMYK to HEX (Color tools): available
- RGB to CMYK (Color tools): available
- CMYK to RGB (Color tools): available
- LAB to RGB (Color tools): available
- RGB to LAB (Color tools): available
- HSV to RGB (Color tools): available
- RGB to HSV (Color tools): available
- CSS-COLOR to HEX (Color tools): available
- RGBA to HEX (Color tools): available
- HSLA to RGB (Color tools): available
- Color format inspector (Color tools): available
- Color palette generator (Color tools): available
- Gradient CSS generator (Color tools): available
- Extract image palette (Color tools): available
- GPX to GEOJSON (GIS): available
- GEOJSON to GPX (GIS): available
- KML to GPX (GIS): available
- GPX to KML (GIS): available
- GEOJSON to CSV (GIS): available
- CSV to GEOJSON (GIS): available
- WKT to GEOJSON (GIS): unavailable
- GEOJSON to WKT (GIS): unavailable
- Geometry validator (GIS): unavailable
- GIS metadata and CRS inspector (GIS): available
- Coordinate format converter (GIS): available
- SHP to GEOJSON (GIS): unavailable
- GEOJSON to SHP (GIS): unavailable
- GPKG to GEOJSON (GIS): unavailable
- GEOJSON to GPKG (GIS): unavailable
- MBOX to EML (Contacts and calendars): available
- EML to MBOX (Contacts and calendars): available
- JSON to VCF (Contacts and calendars): available
- ICS to CSV (Contacts and calendars): available
- CSV to ICS (Contacts and calendars): available
- JSON to ICS (Contacts and calendars): available
- Email metadata inspector (Contacts and calendars): available
- Contact information inspector (Contacts and calendars): available
- Calendar event inspector (Contacts and calendars): available
- JSON to TypeScript definitions (Developer tools): available
- XML formatter (Developer tools): available
- XML minifier (Developer tools): available
- Text encoding converter (Developer tools): available
- JavaScript minifier (Developer tools): unavailable
- JavaScript beautifier (Developer tools): unavailable
- SQL formatter (Developer tools): unavailable
- SQL minifier (Developer tools): unavailable
- HTML text to PDF (Developer tools): available
- Markdown text to PDF (Developer tools): available
- Lua to Python (supported subset) (Developer tools): available
- Lua to JavaScript (supported subset) (Developer tools): available
- Lua data table to JSON (Developer tools): available
- SSA to SRT (Subtitles): available
- SRT to ASS (Subtitles): available
- TTML to SRT (Subtitles): available
- SRT timestamp adjustment (Subtitles): available
- Subtitle encoding conversion (Subtitles): available
- Subtitle synchronization offset (Subtitles): available
- Subtitle format validator (Subtitles): available
- Subtitle information inspector (Subtitles): available
- SQLITE to PARQUET (Databases): unavailable
- PARQUET to SQLITE (Databases): unavailable
- SQL dump inspector (Databases): available
- TTF to OTF (Fonts): available
- OTF to TTF (Fonts): available
- Font preview (Fonts): available
- Font glyph preview (Fonts): available
- TGA to PNG (Game assets): available
- DDS to PNG (Game assets): available
- PNG to TGA (Game assets): available
- PNG to DDS (Game assets): available
- BMP to PNG (Game assets): available
- Texture metadata inspector (Game assets): available
- WAV to OGG (Game assets): unavailable
- OGG to WAV (Game assets): unavailable
- FLAC to WAV (Game assets): unavailable
- WAV to FLAC (Game assets): unavailable
- 3D model preview (3D models): unavailable
- 3D model thumbnail generator (3D models): unavailable
- DAE to GLB (3D models): unavailable
- SVG to DXF (Vector graphics): available
- Dataset schema inspector (Scientific data): available
- Column type analyzer (Scientific data): available
- Dataset sampling and preview (Scientific data): available
- Parquet schema and preview (Scientific data): unavailable
- Feather schema and preview (Scientific data): unavailable
- GeoTIFF to TIFF (GIS): unavailable
