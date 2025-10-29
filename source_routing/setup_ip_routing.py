#!/usr/bin/env python3
# setup_ip_routing.py - 为支持IPv4转发和源路由的交换机配置路由规则

import argparse
import sys
import grpc
import os
from datetime import datetime

# 导入P4Runtime相关库
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../utils/'))
from p4runtime_lib.switch import ShutdownAllSwitchConnections
from p4runtime_lib.switch import SwitchConnection
from p4runtime_lib.helper import P4InfoHelper

def writeIPForwardingRules(p4info_helper, sw, rules):
    """向交换机写入IPv4转发规则"""
    print(f"为交换机 {sw.name} 配置IPv4转发表...")
    
    # 清除现有的表项
    table_id = p4info_helper.get_tables_id("MyIngress.ipv4_lpm")
    sw.DeleteTableEntries(table_id)
    
    # 添加新的转发规则
    for rule in rules:
        table_entry = p4info_helper.buildTableEntry(
            table_name="MyIngress.ipv4_lpm",
            match_fields={
                "hdr.ipv4.dstAddr": (rule["ip_prefix"], rule["prefix_len"])
            },
            action_name="MyIngress.ipv4_forward",
            action_params={
                "port": rule["port"],
                "dst_mac": rule["mac"]
            }
        )
        sw.WriteTableEntry(table_entry)
        print(f"  - 添加路由: {rule['ip_prefix']}/{rule['prefix_len']} -> 端口 {rule['port']}, MAC {rule['mac']}")

def main():
    parser = argparse.ArgumentParser(description='设置IPv4转发和源路由规则')
    parser.add_argument('--p4info', help='p4info protobuf文件路径',
                        type=str, action="store", required=False,
                        default="build/source_routing.p4.p4info.txt")
    parser.add_argument('--bmv2-json', help='bmv2 JSON文件路径',
                        type=str, action="store", required=False,
                        default="build/source_routing.json")
    args = parser.parse_args()
    
    # 检查文件是否存在
    if not os.path.exists(args.p4info):
        print(f"错误: 找不到p4info文件 {args.p4info}")
        return 1
    
    # 初始化P4InfoHelper
    p4info_helper = P4InfoHelper(args.p4info)
    
    try:
        # 连接到每个交换机并配置路由规则
        # 注意: 这里使用的是默认端口，实际使用时可能需要根据环境调整
        switches = [
            SwitchConnection(name='s1', address='127.0.0.1:50051', device_id=0, 
                           proto_dump_file='logs/s1-p4runtime-requests.txt'),
            SwitchConnection(name='s2', address='127.0.0.1:50052', device_id=1, 
                           proto_dump_file='logs/s2-p4runtime-requests.txt'),
            SwitchConnection(name='s3', address='127.0.0.1:50053', device_id=2, 
                           proto_dump_file='logs/s3-p4runtime-requests.txt')
        ]
        
        # 创建日志目录
        os.makedirs('logs', exist_ok=True)
        
        # 连接到所有交换机
        for sw in switches:
            sw.connect()
        
        # 为每个交换机安装P4程序
        for sw in switches:
            sw.SetForwardingPipelineConfig(p4info=p4info_helper.p4info,
                                          bmv2_json_file_path=args.bmv2_json)
            print(f"为交换机 {sw.name} 安装了P4程序")
        
        # 定义每个交换机的IPv4转发规则
        # 基于topology.json中的网络拓扑
        s1_rules = [
            # 直连到h1的流量
            {"ip_prefix": "10.0.1.1", "prefix_len": 32, "port": 1, "mac": "08:00:00:00:01:11"},
            # 前往h2的流量，通过s2
            {"ip_prefix": "10.0.2.0", "prefix_len": 24, "port": 2, "mac": "08:00:00:00:02:00"},
            # 前往h3的流量，通过s3
            {"ip_prefix": "10.0.3.0", "prefix_len": 24, "port": 3, "mac": "08:00:00:00:03:00"},
        ]
        
        s2_rules = [
            # 直连到h2的流量
            {"ip_prefix": "10.0.2.2", "prefix_len": 32, "port": 1, "mac": "08:00:00:00:02:22"},
            # 前往h1的流量，通过s1
            {"ip_prefix": "10.0.1.0", "prefix_len": 24, "port": 2, "mac": "08:00:00:00:01:00"},
            # 前往h3的流量，通过s3
            {"ip_prefix": "10.0.3.0", "prefix_len": 24, "port": 3, "mac": "08:00:00:00:03:00"},
        ]
        
        s3_rules = [
            # 直连到h3的流量
            {"ip_prefix": "10.0.3.3", "prefix_len": 32, "port": 1, "mac": "08:00:00:00:03:33"},
            # 前往h1的流量，通过s1
            {"ip_prefix": "10.0.1.0", "prefix_len": 24, "port": 2, "mac": "08:00:00:00:01:00"},
            # 前往h2的流量，通过s2
            {"ip_prefix": "10.0.2.0", "prefix_len": 24, "port": 3, "mac": "08:00:00:00:02:00"},
        ]
        
        # 为每个交换机配置路由规则
        writeIPForwardingRules(p4info_helper, switches[0], s1_rules)  # s1
        writeIPForwardingRules(p4info_helper, switches[1], s2_rules)  # s2
        writeIPForwardingRules(p4info_helper, switches[2], s3_rules)  # s3
        
        print("\n所有交换机配置完成！")
        print("现在可以使用以下命令测试:")
        print("1. IP转发测试:")
        print("   在h1上运行: ./send.py ip 10.0.2.2")
        print("   在h2上运行: ./receive.py")
        print("\n2. 源路由测试:")
        print("   在h1上运行: ./send.py srcroute 10.0.3.3")
        print("   在h3上运行: ./receive.py")
        
        # 保持连接
        print("\n按Ctrl+C退出...")
        while True:
            pass
            
    except KeyboardInterrupt:
        print("\n正在关闭连接...")
    finally:
        ShutdownAllSwitchConnections()

if __name__ == '__main__':
    main()