#!/usr/bin/env python3
import random
import socket
import sys
import time

from scapy.all import IP, TCP, Ether, get_if_hwaddr, get_if_list, sendp

def get_if():
    ifs=get_if_list()
    iface=None # "h1-eth0"
    for i in get_if_list():
        if "eth0" in i:
            iface=i
            break;
    if not iface:
        print("Cannot find eth0 interface")
        exit(1)
    return iface

def main():

    if len(sys.argv)<3:
        print('pass 2 arguments: <destination> "<message>"')
        print('Supported destinations:')
        print('  - 10.0.1.1 (h1 IP)')
        print('  - 10.0.2.2 (h2 IP)')
        print('  - 10.0.0.1 (special ECMP destination for h1->h2)')
        print('  - 10.0.0.2 (special ECMP destination for h2->h1)')
        exit(1)

    addr = sys.argv[1]
    message = sys.argv[2]
    iface = get_if()

    print("sending on interface %s to %s" % (iface, str(addr)))
    print("message: %s" % message)
    
    # 创建数据包
    pkt = Ether(src=get_if_hwaddr(iface), dst='ff:ff:ff:ff:ff:ff')
    pkt = pkt / IP(dst=addr) / TCP(dport=1234, sport=random.randint(49152,65535)) / message
    
    # 显示数据包信息
    pkt.show2()
    
    # 发送数据包
    sendp(pkt, iface=iface, verbose=False)
    print("Packet sent successfully!")

if __name__ == '__main__':
    main()
