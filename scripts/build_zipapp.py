
#!/usr/bin/env python3
import pathlib, shutil, tempfile, zipapp
root = pathlib.Path(__file__).resolve().parent.parent
out = root / "dist" / "whatsapp-personal-bot.pyz"
out.parent.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    shutil.copytree(root / "src" / "whatsapp_personal_bot", td / "whatsapp_personal_bot")
    (td / "__main__.py").write_text("from whatsapp_personal_bot.cli import main\nimport sys\nsys.exit(main())\n")
    zipapp.create_archive(td, out, interpreter="/usr/bin/env python3", compressed=True)
out.chmod(0o755)
print(out)
