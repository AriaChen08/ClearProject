from pathlib import Path
Path('output').mkdir(exist_ok=True)
Path('output/report.txt').write_text('研究报告导出件\n\n'+Path('manuscript/report.txt').read_text())
print('报告已导出')
