#!/usr/bin/env python3
import sys

from scapy.all import Ether, IPOption, Packet, bind_layers, get_if_list, sniff
from scapy.fields import *
from scapy.layers.inet import _IPOption_HDR, IP, UDP


def get_if():
    ifs=get_if_list()
    iface=None
    for i in get_if_list():
        if "eth0" in i:
            iface=i
            break;
    if not iface:
        print("Cannot find eth0 interface")
        exit(1)
    return iface

# 定义SourceRoute包格式用于解析
class SourceRoute(Packet):
   fields_desc = [ BitField("bos", 0, 1),
                   BitField("port", 0, 15)]

# 正确绑定不同类型的包层
bind_layers(Ether, SourceRoute, type=0x1234)
bind_layers(SourceRoute, SourceRoute, bos=0)
bind_layers(SourceRoute, IP, bos=1)

def handle_pkt(pkt):
    print("\n收到一个数据包:")
    
    # 确定数据包类型并提取有用信息
    if pkt.haslayer(SourceRoute):
        print("类型: 源路由数据包")
        # 计算源路由跳数
        src_route_count = 0
        for layer in pkt.layers():
            if layer.__name__ == 'SourceRoute':
                src_route_count += 1
        print(f"源路由跳数: {src_route_count}")
    elif pkt.haslayer(IP):
        print("类型: IP数据包")
        print(f"源IP: {pkt[IP].src}, 目标IP: {pkt[IP].dst}")
    else:
        print("类型: 未知数据包")
    
    # 打印完整的数据包信息
    pkt.show2()
    sys.stdout.flush()

def main():
    iface = get_if()
    print(f"正在 {iface} 接口上监听数据包")
    print("将捕获UDP端口4321的数据包")
    sys.stdout.flush()
    sniff(filter="udp and port 4321", iface = iface,
          prn = lambda x: handle_pkt(x))

if __name__ == '__main__':
    main()
