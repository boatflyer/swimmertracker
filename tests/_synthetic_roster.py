from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook


def write_roster(path: Path) -> Path:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Age", "Birthday", "Gender", "ID Card #", "Memb. First Name", "Memb. Last Name", "Roster"])
    for index in range(1, 285):
        birthday = "01/01/2007" if index > 276 else "01/01/2012"
        age = 19 if index > 276 else 14
        sheet.append([age, birthday, "F", f"A{index:013X}", f"Swimmer{index}", "Example", "Senior"])
    for index in range(1, 22):
        sheet.append([35, "01/01/1991", "M", None, f"Coach{index}", "Example", "Coaches"])
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    with ZipFile(buffer) as generated, ZipFile(path, "w", compression=ZIP_DEFLATED) as output:
        for item in generated.namelist():
            contents = generated.read(item)
            if item == "xl/_rels/workbook.xml.rels":
                contents = contents.replace(b'Target="/xl/', b'Target="')
            output.writestr(item, contents)
    return path
