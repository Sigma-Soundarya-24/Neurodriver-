import sys

path = r'c:\Users\sigma\Desktop\neurodriver\backend\app\controller\velocity_planner.py'
with open(path, 'rb') as f:
    content = f.read()

txt = content.decode('utf-8')

# Replace yellow soft brake trigger
old = ('        if traffic_light == "YELLOW" or (\r\n'
       '            nearest_dist < self.soft_dist and\r\n'
       '            nearest_obstacle and nearest_obstacle["threat_level"] in ("high", "medium")\r\n'
       '        ):\r\n'
       '            return self._plan(DrivingMode.SOFT_BRAKE,\r\n'
       '                              f"Soft brake: yellow or close obstacle at {nearest_dist:.1f}u")')

new = ('        # YELLOW: do not brake \u2014 car passes through yellow lights\r\n'
       '        if (\r\n'
       '            nearest_dist < self.soft_dist and\r\n'
       '            nearest_obstacle and nearest_obstacle["threat_level"] in ("high", "medium")\r\n'
       '        ):\r\n'
       '            return self._plan(DrivingMode.SOFT_BRAKE,\r\n'
       '                              f"Soft brake: close obstacle at {nearest_dist:.1f}u")')

if old in txt:
    txt = txt.replace(old, new)
    with open(path, 'wb') as f:
        f.write(txt.encode('utf-8'))
    print('SUCCESS: velocity_planner.py patched')
else:
    print('ERROR: old text not found')
    idx = txt.find('if traffic_light == "YELLOW"')
    if idx >= 0:
        print('Found at index', idx)
        print(repr(txt[idx-5:idx+300]))
    sys.exit(1)
