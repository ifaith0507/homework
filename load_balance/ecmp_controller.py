#!/usr/bin/env python3
# ecmp_controller.py - 为负载均衡实验配置ECMP和IPv4转发规则

import argparse
import sys
import grpc
import os
from datetime import datetime

# 导入P4Runtime相关库
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../utils/'))
from p4runtime_lib.switch import ShutdownAllSwitchConnections
from p4runtime_lib.switch import SwitchConnection
from p4runtime_lib.helper import P4InfoHelper

def setup_ecmp_rules(p4info_helper, sw, ecmp_base, ecmp_count, paths):
    """配置ECMP负载均衡规则"""
    print(f"为交换机 {sw.name} 配置ECMP规则...")
    
    # 1. 配置ecmp_group表，匹配目标地址
    for dst_ip in ["10.0.0.1", "10.0.0.2"]:
        # 根据交换机和目标IP确定使用哪个ECMP组
        if (sw.name == "s1" and dst_ip == "10.0.0.1") or \
           (sw.name == "s6" and dst_ip == "10.0.0.2"):
            table_entry = p4info_helper.buildTableEntry(
                table_name="MyIngress.ecmp_group",
                match_fields={
                    "hdr.ipv4.dstAddr": (dst_ip, 32)  # LPM匹配，精确匹配
                },
                action_name="MyIngress.set_ecmp_select",
                action_params={
                    "ecmp_base": ecmp_base,
                    "ecmp_count": ecmp_count
                }
            )
            sw.WriteTableEntry(table_entry)
            print(f"  - 添加ECMP组规则: 目标IP {dst_ip} -> 基础索引 {ecmp_base}, 数量 {ecmp_count}")
    
    # 2. 配置ecmp_nhop表，配置每个路径
    for idx, path in enumerate(paths):
        ecmp_index = ecmp_base + idx
        table_entry = p4info_helper.buildTableEntry(
            table_name="MyIngress.ecmp_nhop",
            match_fields={
                "meta.ecmp_select": ecmp_index
            },
            action_name="MyIngress.set_nhop",
            action_params={
                "nhop_dmac": path["mac"],
                "nhop_ipv4": path["ip"],
                "port": path["port"]
            }
        )
        sw.WriteTableEntry(table_entry)
        print(f"  - 添加ECMP路径 {idx+1}: 索引 {ecmp_index} -> 端口 {path['port']}, MAC {path['mac']}, IP {path['ip']}")

def setup_ipv4_rules(p4info_helper, sw, rules):
    """配置标准IPv4转发规则"""
    print(f"为交换机 {sw.name} 配置IPv4转发规则...")
    
    for rule in rules:
        table_entry = p4info_helper.buildTableEntry(
            table_name="MyIngress.ipv4_lpm",
            match_fields={
                "hdr.ipv4.dstAddr": (rule["ip_prefix"], rule["prefix_len"])
            },
            action_name="MyIngress.ipv4_forward",
            action_params={
                "dst_mac": rule["mac"],
                "port": rule["port"]
            }
        )
        sw.WriteTableEntry(table_entry)
        print(f"  - 添加IPv4路由: {rule['ip_prefix']}/{rule['prefix_len']} -> 端口 {rule['port']}, MAC {rule['mac']}")

def setup_egress_mac(p4info_helper, sw, egress_rules):
    """配置出口MAC重写规则"""
    print(f"为交换机 {sw.name} 配置出口MAC规则...")
    
    for rule in egress_rules:
        table_entry = p4info_helper.buildTableEntry(
            table_name="MyEgress.send_frame",
            match_fields={
                "standard_metadata.egress_port": rule["port"]
            },
            action_name="MyEgress.rewrite_mac",
            action_params={
                "smac": rule["mac"]
            }
        )
        sw.WriteTableEntry(table_entry)
        print(f"  - 添加出口MAC: 端口 {rule['port']} -> MAC {rule['mac']}")

def main():
    parser = argparse.ArgumentParser(description='设置ECMP负载均衡和IPv4转发规则')
    parser.add_argument('--p4info', help='p4info protobuf文件路径',
                        type=str, action="store", required=False,
                        default="build/load_balance.p4.p4info.txt")
    parser.add_argument('--bmv2-json', help='bmv2 JSON文件路径',
                        type=str, action="store", required=False,
                        default="build/load_balance.json")
    args = parser.parse_args()
    
    # 检查文件是否存在
    if not os.path.exists(args.p4info):
        print(f"错误: 找不到p4info文件 {args.p4info}")
        return 1
    
    # 初始化P4InfoHelper
    p4info_helper = P4InfoHelper(args.p4info)
    
    try:
        # 连接到每个交换机
        switches = [
            SwitchConnection(name='s1', address='127.0.0.1:50051', device_id=0, 
                           proto_dump_file='logs/s1-p4runtime-requests.txt'),
            SwitchConnection(name='s2', address='127.0.0.1:50052', device_id=1, 
                           proto_dump_file='logs/s2-p4runtime-requests.txt'),
            SwitchConnection(name='s3', address='127.0.0.1:50053', device_id=2, 
                           proto_dump_file='logs/s3-p4runtime-requests.txt'),
            SwitchConnection(name='s4', address='127.0.0.1:50054', device_id=3, 
                           proto_dump_file='logs/s4-p4runtime-requests.txt'),
            SwitchConnection(name='s5', address='127.0.0.1:50055', device_id=4, 
                           proto_dump_file='logs/s5-p4runtime-requests.txt'),
            SwitchConnection(name='s6', address='127.0.0.1:50056', device_id=5, 
                           proto_dump_file='logs/s6-p4runtime-requests.txt')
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
        
        # 定义每个交换机的规则
        # 1. s1的ECMP规则（h1 -> h2，通过4条路径）
        s1_ecmp_paths = [
            {"port": 2, "mac": "08:00:00:00:02:00", "ip": "10.0.0.1"},  # 通过s2
            {"port": 3, "mac": "08:00:00:00:03:00", "ip": "10.0.0.1"},  # 通过s3
            {"port": 4, "mac": "08:00:00:00:04:00", "ip": "10.0.0.1"},  # 通过s4
            {"port": 5, "mac": "08:00:00:00:05:00", "ip": "10.0.0.1"},  # 通过s5
        ]
        
        # 2. s6的ECMP规则（h2 -> h1，通过4条路径）
        s6_ecmp_paths = [
            {"port": 2, "mac": "08:00:00:00:02:00", "ip": "10.0.0.2"},  # 通过s2
            {"port": 3, "mac": "08:00:00:00:03:00", "ip": "10.0.0.2"},  # 通过s3
            {"port": 4, "mac": "08:00:00:00:04:00", "ip": "10.0.0.2"},  # 通过s4
            {"port": 5, "mac": "08:00:00:00:05:00", "ip": "10.0.0.2"},  # 通过s5
        ]
        
        # 3. IPv4转发规则
        # s1的IPv4规则
        s1_ipv4_rules = [
            {"ip_prefix": "10.0.1.1", "prefix_len": 32, "port": 1, "mac": "08:00:00:00:01:01"},  # 直连到h1
            # 其他流量通过s2, s3, s4, s5路由（备用路径）
            {"ip_prefix": "10.0.2.0", "prefix_len": 24, "port": 2, "mac": "08:00:00:00:02:00"},
        ]
        
        # s2的IPv4规则
        s2_ipv4_rules = [
            {"ip_prefix": "10.0.1.0", "prefix_len": 24, "port": 1, "mac": "08:00:00:00:01:00"},  # 到h1/s1
            {"ip_prefix": "10.0.2.0", "prefix_len": 24, "port": 2, "mac": "08:00:00:00:06:00"},  # 到h2/s6
            {"ip_prefix": "10.0.0.1", "prefix_len": 32, "port": 2, "mac": "08:00:00:00:06:00"},  # ECMP目标
        ]
        
        # s3的IPv4规则
        s3_ipv4_rules = [
            {"ip_prefix": "10.0.1.0", "prefix_len": 24, "port": 1, "mac": "08:00:00:00:01:00"},  # 到h1/s1
            {"ip_prefix": "10.0.2.0", "prefix_len": 24, "port": 2, "mac": "08:00:00:00:06:00"},  # 到h2/s6
            {"ip_prefix": "10.0.0.1", "prefix_len": 32, "port": 2, "mac": "08:00:00:00:06:00"},  # ECMP目标
        ]
        
        # s4的IPv4规则
        s4_ipv4_rules = [
            {"ip_prefix": "10.0.1.0", "prefix_len": 24, "port": 1, "mac": "08:00:00:00:01:00"},  # 到h1/s1
            {"ip_prefix": "10.0.2.0", "prefix_len": 24, "port": 2, "mac": "08:00:00:00:06:00"},  # 到h2/s6
            {"ip_prefix": "10.0.0.1", "prefix_len": 32, "port": 2, "mac": "08:00:00:00:06:00"},  # ECMP目标
        ]
        
        # s5的IPv4规则
        s5_ipv4_rules = [
            {"ip_prefix": "10.0.1.0", "prefix_len": 24, "port": 1, "mac": "08:00:00:00:01:00"},  # 到h1/s1
            {"ip_prefix": "10.0.2.0", "prefix_len": 24, "port": 2, "mac": "08:00:00:00:06:00"},  # 到h2/s6
            {"ip_prefix": "10.0.0.1", "prefix_len": 32, "port": 2, "mac": "08:00:00:00:06:00"},  # ECMP目标
        ]
        
        # s6的IPv4规则
        s6_ipv4_rules = [
            {"ip_prefix": "10.0.2.2", "prefix_len": 32, "port": 1, "mac": "08:00:00:00:02:02"},  # 直连到h2
            # 其他流量通过s2, s3, s4, s5路由（备用路径）
            {"ip_prefix": "10.0.1.0", "prefix_len": 24, "port": 2, "mac": "08:00:00:00:02:00"},
        ]
        
        # 4. 出口MAC规则
        # 为每个交换机配置出口端口的MAC地址
        switch_mac_rules = {
            "s1": [
                {"port": 1, "mac": "08:00:00:00:01:00"},
                {"port": 2, "mac": "08:00:00:00:01:00"},
                {"port": 3, "mac": "08:00:00:00:01:00"},
                {"port": 4, "mac": "08:00:00:00:01:00"},
                {"port": 5, "mac": "08:00:00:00:01:00"},
            ],
            "s2": [
                {"port": 1, "mac": "08:00:00:00:02:00"},
                {"port": 2, "mac": "08:00:00:00:02:00"},
            ],
            "s3": [
                {"port": 1, "mac": "08:00:00:00:03:00"},
                {"port": 2, "mac": "08:00:00:00:03:00"},
            ],
            "s4": [
                {"port": 1, "mac": "08:00:00:00:04:00"},
                {"port": 2, "mac": "08:00:00:00:04:00"},
            ],
            "s5": [
                {"port": 1, "mac": "08:00:00:00:05:00"},
                {"port": 2, "mac": "08:00:00:00:05:00"},
            ],
            "s6": [
                {"port": 1, "mac": "08:00:00:00:06:00"},
                {"port": 2, "mac": "08:00:00:00:06:00"},
                {"port": 3, "mac": "08:00:00:00:06:00"},
                {"port": 4, "mac": "08:00:00:00:06:00"},
                {"port": 5, "mac": "08:00:00:00:06:00"},
            ],
        }
        
        # 应用所有规则
        # s1配置
        setup_ecmp_rules(p4info_helper, switches[0], 1, 4, s1_ecmp_paths)  # s1的ECMP
        setup_ipv4_rules(p4info_helper, switches[0], s1_ipv4_rules)        # s1的IPv4规则
        setup_egress_mac(p4info_helper, switches[0], switch_mac_rules["s1"])  # s1的出口MAC
        
        # s2配置
        setup_ipv4_rules(p4info_helper, switches[1], s2_ipv4_rules)        # s2的IPv4规则
        setup_egress_mac(p4info_helper, switches[1], switch_mac_rules["s2"])  # s2的出口MAC
        
        # s3配置
        setup_ipv4_rules(p4info_helper, switches[2], s3_ipv4_rules)        # s3的IPv4规则
        setup_egress_mac(p4info_helper, switches[2], switch_mac_rules["s3"])  # s3的出口MAC
        
        # s4配置
        setup_ipv4_rules(p4info_helper, switches[3], s4_ipv4_rules)        # s4的IPv4规则
        setup_egress_mac(p4info_helper, switches[3], switch_mac_rules["s4"])  # s4的出口MAC
        
        # s5配置
        setup_ipv4_rules(p4info_helper, switches[4], s5_ipv4_rules)        # s5的IPv4规则
        setup_egress_mac(p4info_helper, switches[4], switch_mac_rules["s5"])  # s5的出口MAC
        
        # s6配置
        setup_ecmp_rules(p4info_helper, switches[5], 1, 4, s6_ecmp_paths)  # s6的ECMP
        setup_ipv4_rules(p4info_helper, switches[5], s6_ipv4_rules)        # s6的IPv4规则
        setup_egress_mac(p4info_helper, switches[5], switch_mac_rules["s6"])  # s6的出口MAC
        
        print("\n所有交换机配置完成！")
        print("现在可以使用以下命令测试:")
        print("1. 从h1到h2的ECMP负载均衡测试:")
        print("   在h1上运行: ./send.py 10.0.0.1 'Hello from h1'")
        print("   在h2上运行: ./receive.py")
        print("\n2. 从h2到h1的ECMP负载均衡测试:")
        print("   在h2上运行: ./send.py 10.0.0.2 'Hello from h2'")
        print("   在h1上运行: ./receive.py")
        print("\n3. 标准IPv4转发测试:")
        print("   在h1上运行: ./send.py 10.0.2.2 'Direct IP test'")
        print("   在h2上运行: ./receive.py")
        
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