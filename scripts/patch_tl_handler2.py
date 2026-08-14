import sys

path = r'c:\Users\sigma\Desktop\neurodriver\backend\app\controller\traffic_light_handler.py'
with open(path, 'rb') as f:
    content = f.read()
txt = content.decode('utf-8')

# Change 1: Add stop_distance parameter to __init__
old_init = ('    def __init__(\r\n'
            '        self,\r\n'
            '        decel_distance: float = 18.0,\r\n'
            '        resume_time:    float = 2.5,\r\n'
            '    ):\r\n'
            '        self.decel_dist  = decel_distance\r\n'
            '        self.resume_time = resume_time\r\n')

new_init = ('    def __init__(\r\n'
            '        self,\r\n'
            '        decel_distance: float = 22.0,  # begin slowing at this distance\r\n'
            '        stop_distance:  float = 12.0,  # only fully stop when closer than this\r\n'
            '        resume_time:    float = 2.0,\r\n'
            '    ):\r\n'
            '        self.decel_dist  = decel_distance\r\n'
            '        self.stop_dist   = stop_distance\r\n'
            '        self.resume_time = resume_time\r\n')

if old_init in txt:
    txt = txt.replace(old_init, new_init)
    print('Patch 1 applied: added stop_distance parameter')
else:
    print('ERROR: Patch 1 not found')
    idx = txt.find('def __init__')
    print(repr(txt[idx:idx+300]))
    sys.exit(1)

# Change 2: Update DECELERATING transition to only enter STOPPED when within stop_distance
old_decel = ('        elif s == TLState.DECELERATING:\r\n'
             '            if light_state == "GREEN":\r\n'
             '                self._fsm_state = TLState.PROCEEDING\r\n'
             '            elif current_speed_kmh < 2.0:\r\n'
             '                self._fsm_state = TLState.STOPPED\r\n'
             '            # Stay decelerating while RED and still moving\r\n')

new_decel = ('        elif s == TLState.DECELERATING:\r\n'
             '            if light_state != "RED":\r\n'
             '                # Light changed (GREEN or YELLOW) \u2014 resume\r\n'
             '                self._fsm_state = TLState.PROCEEDING\r\n'
             '            elif nearest_light_dist <= self.stop_dist and current_speed_kmh < 4.0:\r\n'
             '                # Only fully stop when right at the intersection\r\n'
             '                self._fsm_state = TLState.STOPPED\r\n'
             '            elif nearest_light_dist > self.decel_dist:\r\n'
             '                # Passed the decel zone without stopping (e.g. light flipped to\r\n'
             '                # green), resume cruise\r\n'
             '                self._fsm_state = TLState.PROCEEDING\r\n'
             '            # else: still approaching \u2014 keep decelerating\r\n')

if old_decel in txt:
    txt = txt.replace(old_decel, new_decel)
    print('Patch 2 applied: stop only within stop_distance')
else:
    print('ERROR: Patch 2 not found')
    idx = txt.find('elif s == TLState.DECELERATING')
    print(repr(txt[idx:idx+300]))
    sys.exit(1)

# Change 3: update signature of update() to include nearest_light_dist in inner scope
# Already has nearest_light_dist as parameter, just need to pass it to the elif transition above
# But the elif block now references nearest_light_dist, which is already a parameter, so no change needed.

with open(path, 'wb') as f:
    f.write(txt.encode('utf-8'))

print('SUCCESS: traffic_light_handler.py fully patched')
