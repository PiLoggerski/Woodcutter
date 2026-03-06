import minescript as ms
from math import floor, sqrt, atan, pi, acos
from time import sleep
from pynput import keyboard
import threading
from queue import Queue, Empty
from concurrent.futures import ThreadPoolExecutor, as_completed


def find_blocks(player_pos: list, reach:int, blocks: list) -> list:
    x = floor(player_pos[0])
    y = floor(player_pos[1])
    z = floor(player_pos[2])

    reach_up = 4
    reach_sideways = 3

    blocks_set = set(blocks)
    getblock = ms.getblock
    append = list.append


    found = []

    player_dir = ms.player_orientation()[0]
    if player_dir > 360:
        player_dir%=360
    elif player_dir < -360:
        player_dir*=-1
        player_dir%=360
        player_dir*=-1
    if player_dir > 180:
        player_dir *= -1
        player_dir %= 180
        player_dir *= -1
    elif player_dir < -180:
        player_dir %= 180
    

    if 45 <= abs(player_dir) <= 135:
        d = - reach * player_dir/abs(player_dir)
        nx = x + d
        for iy in range(0, reach_up+1):
            ny = y + iy
            for iz in range(-reach_sideways, reach_sideways+1):
                nz = z + iz
                if getblock(nx, ny, nz) in blocks_set:
                    append(found, [nx,ny,nz])
        

    else:
        d = - reach * (abs(player_dir)-45)/abs(abs(player_dir)-45)
        nz = z + d
        for iy in range(0, reach_up+1):
            ny = y + iy
            for ix in range(-reach_sideways, reach_sideways+1):
                nx = x + ix
                if getblock(nx, ny, nz) in blocks_set:
                    append(found, [nx,ny,nz])
        

    return found



def look_at_block(target: list, player_pos:list) -> None:

    block = [
        target[0]+0.5,
        target[1]+0.5,
        target[2]+0.5
    ]

    eye_height = 1.62
    point_c = (block[0], player_pos[1]+eye_height, block[2]) # auxiliary point so next calculations are easier to read and write
    x_del = point_c[0] - player_pos[0]
    z_del = point_c[2] - player_pos[2]
    distance = sqrt((x_del)**2 + (z_del)**2)
    height = abs(block[1] - point_c[1])

    yaw = acos((z_del**2 + distance**2 - x_del**2) / (2*z_del*distance))/pi*180

    if point_c[0]>player_pos[0]:
        yaw *= -1

    pitch = atan(height/distance)/pi*180
    
    if block[1]>point_c[1]:
        pitch *= -1


    direction = ms.player_orientation()

    if direction[0] > 180:
        direction[0]*=-1
        direction[0]%=180
        direction[0]*=-1
    elif direction[0] < -180:
        direction[0]%=180

    dy = (yaw-direction[0])

    if dy>180:
        dy = -(360-dy)
    elif dy<-180:
        dy = 360+dy

    dp = (pitch-direction[1])

    delta = max(abs(dy), abs(dp))
    n = round(2*sqrt(delta))
    if n == 0:
        n = 1
            
    dy/=n
    dp/=n
    for i in range(n):
        y = direction[0]
        p = direction[1]
        ms.player_set_orientation(y+dy, p+dp)
        direction[0]+=dy
        direction[1]+=dp
        
        sleep(0.015)


block_list = ["minecraft:oak_wood[axis=x]", "minecraft:oak_wood[axis=y]", "minecraft:oak_wood[axis=z]"]

find_blocks_queue = Queue()
mine_blocks_queue = Queue()
stop_event = threading.Event()
STOP = object()
lock = threading.Lock()
blocks_mined = 0

walk:bool = False

def positioner():
    global blocks_mined
    old_pos:list = None
    old_mined:int = 0
    while not stop_event.is_set():
        
        pos = ms.player_position()

        if pos != old_pos:
            clear_queue(mine_blocks_queue)
            find_blocks_queue.put(pos)
            old_pos = pos

        elif old_mined < blocks_mined-2:
            clear_queue(mine_blocks_queue)
            find_blocks_queue.put(pos)
            old_mined = blocks_mined

        sleep(0.3)

    find_blocks_queue.put(STOP)


def checker():
    global walk
    while True:
        
        try:
            pos = find_blocks_queue.get(timeout=1)
            if pos is STOP:
                mine_blocks_queue.put(STOP)
                find_blocks_queue.put(STOP)
                find_blocks_queue.task_done()
                break

        except Empty:
            continue

        offsets = range(1,5)

        futures = {
            executor.submit(check_blocks, pos, offset, block_list): i for i, offset in enumerate(offsets)
        }
        results = [None] * len(offsets)
        for future in as_completed(futures):
            index = futures[future]
            results[index] = future.result()

        for wall in results:
            if wall:
                for block in wall:
                    if block:
                        task = [block, pos, 0]
                        mine_blocks_queue.put(task)

        find_blocks_queue.task_done()

def check_blocks(pos:list, offset:int, block_list) -> list:
    return find_blocks(pos, offset, block_list)
    


def miner():
    global blocks_mined
    while True:
        try:
            task = mine_blocks_queue.get(timeout=1)
            if task is STOP:
                mine_blocks_queue.put(STOP)
                mine_blocks_queue.task_done()
                ms.player_press_attack(False)
                break

        except Empty:
            continue
        
        block_found = task[0]
        player_pos = task [1]

        
        look_at_block(block_found, player_pos)
        try:
            targeted_block = ms.player_get_targeted_block()[0]
        except TypeError:
            targeted_block = []
        if block_found == targeted_block:
            ms.player_press_attack(True)
            with lock:
                blocks_mined += 1
            sleep(1.8)
            ms.player_press_attack(False)
        else:
            task[2] += 1
            if task[2] <=2:
                mine_blocks_queue.put(task)


        mine_blocks_queue.task_done()


def clear_queue(q):
    while True:
        try:
            q.get_nowait()
            q.task_done()
        except Empty:
            break


def on_press(key):
    if key == keyboard.Key.delete:
        stop_event.set()
        return False

executor = ThreadPoolExecutor(max_workers=4)
   
threading.Thread(target=checker).start()
threading.Thread(target=miner).start()

listener = keyboard.Listener(on_press=on_press)
listener.start()

positioner()