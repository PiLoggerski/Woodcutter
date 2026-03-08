import minescript as ms
from math import floor, sqrt, atan, pi, acos
from time import sleep
from pynput import keyboard
import threading
from queue import Queue, Empty
from concurrent.futures import ThreadPoolExecutor, as_completed


def get_player_main_hand_item() -> str:
    player_hand_items = str(ms.player_hand_items())
    main_hand = ""
    try:
        a = (player_hand_items.index("'item': '")) + 9
        for i in player_hand_items[a:]:
            if i == "'":
                break
            main_hand+=i

    except ValueError:
        pass

    return main_hand


def get_player_orientation() -> list:
    yaw, pitch = ms.player_orientation()

    if yaw > 180 or yaw < -180:
        yaw%=360
        if yaw > 180:
            yaw *= -1
            yaw %= 180
            yaw *= -1
        else:
            yaw %= 180
        
    return [yaw, pitch]


def find_blocks(player_pos: list, reach:int, blocks: list) -> list:
    x = floor(player_pos[0])
    y = floor(player_pos[1])
    z = floor(player_pos[2])

    reach_up = 4
    reach_sideways = 3

    blocks_set = set(blocks)
    getblock = ms.getblock
    append = list.append


    player_dir = get_player_orientation()[0]
    
    found = []
    if 45 <= abs(player_dir) <= 135:
        d = reach if player_dir<0 else -reach
        nx = x + d

        for iy in range(0, reach_up+1):
            ny = y + iy
            for iz in range(-reach_sideways, reach_sideways+1):
                nz = z + iz
                if getblock(nx, ny, nz) in blocks_set:
                    append(found, [nx,ny,nz])
        

    else:
        d = reach if -45<player_dir<45 else -reach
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


    direction = get_player_orientation()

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
    for _ in range(n):
        direction[0]+=dy
        direction[1]+=dp
        ms.player_set_orientation(direction[0]+dy, direction[1]+dp)
        
        sleep(0.015)



axes = {"minecraft:wooden_axe":1.5,"minecraft:stone_axe":0.75,"minecraft:copper_axe":0.6,"minecraft:iron_axe":0.5,"minecraft:golden_axe":0.25,"minecraft:diamond_axe":0.4,"minecraft:netherite_axe":0.35}
axe = get_player_main_hand_item()
if axe == "": raise AttributeError("You haven't equipped any axe")
sleep_duration = axes[axe] + 0.3

# this is useful only on a certain minecraft servers with axe - mined wood type progression
block_list_by_axe = {"minecraft:wooden_axe": ["minecraft:oak_wood[axis=x]", "minecraft:oak_wood[axis=y]", "minecraft:oak_wood[axis=z]"], "minecraft:stone_axe":["minecraft:birch_wood[axis=x]", "minecraft:birch_wood[axis=y]", "minecraft:birch_wood[axis=z]"]}
block_list = block_list_by_axe[axe]


find_blocks_queue = Queue()
mine_blocks_queue = Queue()
stop_event = threading.Event()
ready_to_mine = threading.Event()
STOP = object()
lock = threading.Lock()
blocks_mined = 0



def positioner():
    global blocks_mined
    old_pos:list = None
    old_mined:int = 0
    tries = 0
    while not stop_event.is_set():
        
        pos = ms.player_position()

        if pos != old_pos:
            clear_queue(mine_blocks_queue)
            find_blocks_queue.put(pos)
            old_pos = pos
            tries = 0
        

        elif old_mined < blocks_mined:
            clear_queue(mine_blocks_queue)
            find_blocks_queue.put(pos)
            old_mined = blocks_mined
            tries = 0

        
        elif mine_blocks_queue.qsize() == 0 and tries<3:
            find_blocks_queue.put(pos)
            tries+=1


        sleep(0.3)

    clear_queue(find_blocks_queue)
    clear_queue(mine_blocks_queue)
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
            executor.submit(find_blocks, pos, offset, block_list): i for i, offset in enumerate(offsets)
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


def miner():
    global blocks_mined
    while True:

        if not ready_to_mine.wait(timeout=0.5):
            continue

        try:
            task = mine_blocks_queue.get(timeout=1)
            if task is STOP:
                mine_blocks_queue.put(STOP)
                mine_blocks_queue.task_done()
                break

        except Empty:
            continue
        
        block_found = task[0]
        player_pos = task [1]

        try:
            look_at_block(block_found, player_pos) 
            targeted_block = ms.player_get_targeted_block()[0]

        except TypeError:
            targeted_block = []


        if block_found == targeted_block:
            ms.player_press_attack(True)

            with lock:
                blocks_mined += 1

            sleep(sleep_duration)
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
        ready_to_mine.clear()
        stop_event.set()

        ms.player_press_attack(False)
        sleep(0.5)
        ready_to_mine.set()
   
        ms.echo("Beavers left your body!")
        return False
    
    elif key == keyboard.KeyCode.from_char("m"):
        if ready_to_mine.is_set():
            ready_to_mine.clear()
        else:
            ready_to_mine.set()


ms.echo("Beavers have possesed your body!\nTo exorcise them press \"DEL\" button.\nTo make them start or pause chopping wood press \"m\"")

executor = ThreadPoolExecutor(max_workers=4)
   
threading.Thread(target=checker).start()
threading.Thread(target=miner).start()

listener = keyboard.Listener(on_press=on_press)
listener.start()

positioner()