import sys

path = r'c:\Users\sigma\Desktop\neurodriver\backend\app\controller\traffic_light_handler.py'
with open(path, 'rb') as f:
    content = f.read()

txt = content.decode('utf-8')

# Change 1: Remove YELLOW from DECELERATING trigger, and split into two zones:
# - decel zone: 12-30u  -> decelerate (only RED)
# - stop zone:  <12u    -> stop (only RED)
old_proceeding = ('        if s == TLState.PROCEEDING:\r\n'
                  '            if light_state in ("RED", "YELLOW") and nearest_light_dist < self.decel_dist:\r\n'
                  '                self._fsm_state = TLState.DECELERATING\r\n')

new_proceeding = ('        if s == TLState.PROCEEDING:\r\n'
                  '            # YELLOW: pass through \u2014 only RED triggers deceleration\r\n'
                  '            if light_state == "RED" and nearest_light_dist < self.decel_dist:\r\n'
                  '                self._fsm_state = TLState.DECELERATING\r\n')

if old_proceeding in txt:
    txt = txt.replace(old_proceeding, new_proceeding)
    print('Patch 1 applied: removed YELLOW from DECELERATING trigger')
else:
    print('ERROR: Patch 1 not found')
    idx = txt.find('if light_state in ("RED", "YELLOW")')
    print(repr(txt[max(0,idx-50):idx+200]))
    sys.exit(1)

with open(path, 'wb') as f:
    f.write(txt.encode('utf-8'))

print('SUCCESS: traffic_light_handler.py patched')
