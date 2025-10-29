#!/usr/bin/env python3
import os
import sys
from datetime import datetime

from scapy.all import (
    get_if_list,
    sniff,
    IP,
    TCP
)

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

def handle_pkt(pkt):
    current_time = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"\n[{current_time}] 收到数据包:")
    
    # 检查是否为IP数据包
    if IP in pkt:
        ip_layer = pkt[IP]
        print(f"  类型: IPv4 数据包")
        print(f"  源IP: {ip_layer.src}  ->  目标IP: {ip_layer.dst}")
        print(f"  协议: {ip_layer.proto} (TCP:6, UDP:17)")
        print(f"  TTL: {ip_layer.ttl}")
        
        # 判断是否为ECMP特殊目标
        if ip_layer.dst == "10.0.0.1":
            print(f"  特殊标记: 这是从h1到h2的ECMP负载均衡流量")
        elif ip_layer.dst == "10.0.0.2":
            print(f"  特殊标记: 这是从h2到h1的ECMP负载均衡流量")
        
        # 检查是否包含TCP层
        if TCP in pkt:
            tcp_layer = pkt[TCP]
            print(f"  TCP 源端口: {tcp_layer.sport}  ->  TCP 目标端口: {tcp_layer.dport}")
            
            # 尝试提取负载数据
            if pkt.haslayer('Raw'):
                payload = pkt['Raw'].load
                try:
                    # 尝试解码为字符串
                    decoded_payload = payload.decode('utf-8', errors='replace')
                    print(f"  负载内容: {decoded_payload}")
                except:
                    print(f"  负载内容: (二进制数据，长度: {len(payload)}字节)")
    else:
        print(f"  类型: 非IP数据包")
    
    # 显示数据包长度
    print(f"  数据包长度: {len(pkt)} 字节")
    sys.stdout.flush()

def main():
    ifaces = [i for i in os.listdir('/sys/class/net/') if 'eth' in i]
    iface = ifaces[0]
    print(f"[{datetime.now().strftime('%H:%M:%S')}] 开始在接口 {iface} 上监听数据包...")
    print("提示: 使用Ctrl+C停止监听")
    sys.stdout.flush()
    
    # 监听所有TCP流量
    sniff(filter="tcp", iface = iface, prn = lambda x: handle_pkt(x))

if __name__ == '__main__':
    main()
