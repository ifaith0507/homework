#!/usr/bin/env python3
import argparse
import os
import sys
from time import sleep
import datetime

import grpc

# Import P4Runtime lib from parent utils dir
# Probably there's a better way of doing this.
sys.path.append(
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 '../../utils/'))
import p4runtime_lib.bmv2
import p4runtime_lib.helper
from p4runtime_lib.error_utils import printGrpcError
from p4runtime_lib.switch import ShutdownAllSwitchConnections

SWITCH_TO_HOST_PORT = 1
SWITCH_TO_SWITCH_PORT_1_2 = 2
SWITCH_TO_SWITCH_PORT_1_3 = 3
SWITCH_TO_SWITCH_PORT_2_3 = 3


def writeTunnelRules(p4info_helper, ingress_sw, egress_sw, transit_switches, tunnel_id,
                     dst_eth_addr, dst_ip_addr, transit_port_map=None):
    """
    Installs rules for tunnel communication:
    1) An tunnel ingress rule on the ingress switch in the ipv4_lpm table that
       encapsulates traffic into a tunnel with the specified ID
    2) Transit rules on transit switches that forward traffic based on
       the specified ID
    3) An tunnel egress rule on the egress switch that decapsulates traffic
       with the specified ID and sends it to the host

    :param p4info_helper: the P4Info helper
    :param ingress_sw: the ingress switch connection
    :param egress_sw: the egress switch connection
    :param transit_switches: list of transit switch connections
    :param tunnel_id: the specified tunnel ID
    :param dst_eth_addr: the destination IP to match in the ingress rule
    :param dst_ip_addr: the destination Ethernet address to write in the
                        egress rule
    :param transit_port_map: dictionary mapping switch name to output port
    """
    # 1) Tunnel Ingress Rule
    table_entry = p4info_helper.buildTableEntry(
        table_name="MyIngress.ipv4_lpm",
        match_fields={
            "hdr.ipv4.dstAddr": (dst_ip_addr, 32)
        },
        action_name="MyIngress.myTunnel_ingress",
        action_params={
            "dst_id": tunnel_id,
        })
    ingress_sw.WriteTableEntry(table_entry)
    print("Installed ingress tunnel rule on %s" % ingress_sw.name)

    # 2) Tunnel Transit Rules
    for switch in transit_switches:
        if switch.name in transit_port_map:
            port = transit_port_map[switch.name]
            table_entry = p4info_helper.buildTableEntry(
                table_name="MyIngress.myTunnel_exact",
                match_fields={
                    "hdr.myTunnel.dst_id": tunnel_id
                },
                action_name="MyIngress.myTunnel_forward",
                action_params={
                    "port": port
                })
            switch.WriteTableEntry(table_entry)
            print("Installed transit tunnel rule on %s for tunnel %d to port %d" % 
                  (switch.name, tunnel_id, port))

    # 3) Tunnel Egress Rule
    # For our topology, the host will always be located on port 1
    table_entry = p4info_helper.buildTableEntry(
        table_name="MyIngress.myTunnel_exact",
        match_fields={
            "hdr.myTunnel.dst_id": tunnel_id
        },
        action_name="MyIngress.myTunnel_egress",
        action_params={
            "dstAddr": dst_eth_addr,
            "port": SWITCH_TO_HOST_PORT
        })
    egress_sw.WriteTableEntry(table_entry)
    print("Installed egress tunnel rule on %s" % egress_sw.name)


def readTableRules(p4info_helper, sw):
    """
    Reads the table entries from all tables on the switch.

    :param p4info_helper: the P4Info helper
    :param sw: the switch connection
    """
    print('\n----- Reading tables rules for %s -----' % sw.name)
    for response in sw.ReadTableEntries():
        for entity in response.entities:
            entry = entity.table_entry
            # TODO For extra credit, you can use the p4info_helper to translate
            #      the IDs in the entry to names
            print(entry)
            print('-----')


def printCounter(p4info_helper, sw, counter_name, index):
    """
    Reads the specified counter at the specified index from the switch. In our
    program, the index is the tunnel ID. If the index is 0, it will return all
    values from the counter.

    :param p4info_helper: the P4Info helper
    :param sw:  the switch connection
    :param counter_name: the name of the counter from the P4 program
    :param index: the counter index (in our case, the tunnel ID)
    :return: packet_count, byte_count
    """
    packet_count = 0
    byte_count = 0
    for response in sw.ReadCounters(p4info_helper.get_counters_id(counter_name), index):
        for entity in response.entities:
            counter = entity.counter_entry
            packet_count = counter.data.packet_count
            byte_count = counter.data.byte_count
            print("%s %s %d: %d packets (%d bytes)" % (
                sw.name, counter_name, index,
                packet_count, byte_count
            ))
    return packet_count, byte_count

def writeCounterToFile(sw_name, counter_name, index, packet_count, byte_count):
    """
    Writes counter information to a file

    :param sw_name: switch name
    :param counter_name: counter name
    :param index: tunnel ID
    :param packet_count: number of packets
    :param byte_count: number of bytes
    """
    # Create counters directory if it doesn't exist
    if not os.path.exists('counters'):
        os.makedirs('counters')
    
    # Create filename based on switch name and counter name
    filename = f"counters/{sw_name}_{counter_name.split('.')[-1]}.log"
    
    # Get current timestamp
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Write to file
    with open(filename, 'a') as f:
        f.write(f"{timestamp}, {index}, {packet_count}, {byte_count}\n")

def main(p4info_file_path, bmv2_file_path):
    # Instantiate a P4Runtime helper from the p4info file
    p4info_helper = p4runtime_lib.helper.P4InfoHelper(p4info_file_path)

    try:
        # Create a switch connection object for s1, s2, and s3;
        # this is backed by a P4Runtime gRPC connection.
        # Also, dump all P4Runtime messages sent to switch to given txt files.
        s1 = p4runtime_lib.bmv2.Bmv2SwitchConnection(
            name='s1',
            address='127.0.0.1:50051',
            device_id=0,
            proto_dump_file='logs/s1-p4runtime-requests.txt')
        s2 = p4runtime_lib.bmv2.Bmv2SwitchConnection(
            name='s2',
            address='127.0.0.1:50052',
            device_id=1,
            proto_dump_file='logs/s2-p4runtime-requests.txt')
        s3 = p4runtime_lib.bmv2.Bmv2SwitchConnection(
            name='s3',
            address='127.0.0.1:50053',
            device_id=2,
            proto_dump_file='logs/s3-p4runtime-requests.txt')

        # Send master arbitration update message to establish this controller as
        # master (required by P4Runtime before performing any other write operation)
        s1.MasterArbitrationUpdate()
        s2.MasterArbitrationUpdate()
        s3.MasterArbitrationUpdate()

        # Install the P4 program on the switches
        s1.SetForwardingPipelineConfig(p4info=p4info_helper.p4info,
                                       bmv2_json_file_path=bmv2_file_path)
        print("Installed P4 Program using SetForwardingPipelineConfig on s1")
        s2.SetForwardingPipelineConfig(p4info=p4info_helper.p4info,
                                       bmv2_json_file_path=bmv2_file_path)
        print("Installed P4 Program using SetForwardingPipelineConfig on s2")
        s3.SetForwardingPipelineConfig(p4info=p4info_helper.p4info,
                                       bmv2_json_file_path=bmv2_file_path)
        print("Installed P4 Program using SetForwardingPipelineConfig on s3")

        # Define tunnel IDs for all host pairs
        # h1 to h2: tunnel 100
        # h1 to h3: tunnel 101
        # h2 to h1: tunnel 200
        # h2 to h3: tunnel 201
        # h3 to h1: tunnel 300
        # h3 to h2: tunnel 301

        # Write the rules that tunnel traffic from h1 to h2 (direct path through s1-s2)
        writeTunnelRules(p4info_helper, ingress_sw=s1, egress_sw=s2, 
                         transit_switches=[], tunnel_id=100,
                         dst_eth_addr="08:00:00:00:02:22", dst_ip_addr="10.0.2.2",
                         transit_port_map={})

        # Write the rules that tunnel traffic from h1 to h3 (direct path through s1-s3)
        writeTunnelRules(p4info_helper, ingress_sw=s1, egress_sw=s3, 
                         transit_switches=[], tunnel_id=101,
                         dst_eth_addr="08:00:00:00:03:33", dst_ip_addr="10.0.3.3",
                         transit_port_map={})

        # Write the rules that tunnel traffic from h2 to h1 (direct path through s2-s1)
        writeTunnelRules(p4info_helper, ingress_sw=s2, egress_sw=s1, 
                         transit_switches=[], tunnel_id=200,
                         dst_eth_addr="08:00:00:00:01:11", dst_ip_addr="10.0.1.1",
                         transit_port_map={})

        # Write the rules that tunnel traffic from h2 to h3 (direct path through s2-s3)
        writeTunnelRules(p4info_helper, ingress_sw=s2, egress_sw=s3, 
                         transit_switches=[], tunnel_id=201,
                         dst_eth_addr="08:00:00:00:03:33", dst_ip_addr="10.0.3.3",
                         transit_port_map={})

        # Write the rules that tunnel traffic from h3 to h1 (direct path through s3-s1)
        writeTunnelRules(p4info_helper, ingress_sw=s3, egress_sw=s1, 
                         transit_switches=[], tunnel_id=300,
                         dst_eth_addr="08:00:00:00:01:11", dst_ip_addr="10.0.1.1",
                         transit_port_map={})

        # Write the rules that tunnel traffic from h3 to h2 (direct path through s3-s2)
        writeTunnelRules(p4info_helper, ingress_sw=s3, egress_sw=s2, 
                         transit_switches=[], tunnel_id=301,
                         dst_eth_addr="08:00:00:00:02:22", dst_ip_addr="10.0.2.2",
                         transit_port_map={})

        # Add transit rules for all paths
        # For s1, add transit rules for traffic passing through
        transit_rules = [
            # From s2 to s3 through s1
            (s1, 201, SWITCH_TO_SWITCH_PORT_1_3),
            # From s3 to s2 through s1
            (s1, 301, SWITCH_TO_SWITCH_PORT_1_2),
        ]
        
        for switch, tunnel_id, port in transit_rules:
            table_entry = p4info_helper.buildTableEntry(
                table_name="MyIngress.myTunnel_exact",
                match_fields={
                    "hdr.myTunnel.dst_id": tunnel_id
                },
                action_name="MyIngress.myTunnel_forward",
                action_params={
                    "port": port
                })
            switch.WriteTableEntry(table_entry)
            print(f"Installed transit rule on {switch.name} for tunnel {tunnel_id} to port {port}")

        # Read table entries from all switches
        readTableRules(p4info_helper, s1)
        readTableRules(p4info_helper, s2)
        readTableRules(p4info_helper, s3)

        # Print the tunnel counters every 2 seconds and save to files
        while True:
            sleep(2)
            print('\n----- Reading tunnel counters -----')
            
            # h1 to h2
            pkt1, bytes1 = printCounter(p4info_helper, s1, "MyIngress.ingressTunnelCounter", 100)
            writeCounterToFile(s1.name, "MyIngress.ingressTunnelCounter", 100, pkt1, bytes1)
            
            pkt2, bytes2 = printCounter(p4info_helper, s2, "MyIngress.egressTunnelCounter", 100)
            writeCounterToFile(s2.name, "MyIngress.egressTunnelCounter", 100, pkt2, bytes2)
            
            # h2 to h1
            pkt3, bytes3 = printCounter(p4info_helper, s2, "MyIngress.ingressTunnelCounter", 200)
            writeCounterToFile(s2.name, "MyIngress.ingressTunnelCounter", 200, pkt3, bytes3)
            
            pkt4, bytes4 = printCounter(p4info_helper, s1, "MyIngress.egressTunnelCounter", 200)
            writeCounterToFile(s1.name, "MyIngress.egressTunnelCounter", 200, pkt4, bytes4)
            
            # h1 to h3
            pkt5, bytes5 = printCounter(p4info_helper, s1, "MyIngress.ingressTunnelCounter", 101)
            writeCounterToFile(s1.name, "MyIngress.ingressTunnelCounter", 101, pkt5, bytes5)
            
            pkt6, bytes6 = printCounter(p4info_helper, s3, "MyIngress.egressTunnelCounter", 101)
            writeCounterToFile(s3.name, "MyIngress.egressTunnelCounter", 101, pkt6, bytes6)
            
            # h3 to h1
            pkt7, bytes7 = printCounter(p4info_helper, s3, "MyIngress.ingressTunnelCounter", 300)
            writeCounterToFile(s3.name, "MyIngress.ingressTunnelCounter", 300, pkt7, bytes7)
            
            pkt8, bytes8 = printCounter(p4info_helper, s1, "MyIngress.egressTunnelCounter", 300)
            writeCounterToFile(s1.name, "MyIngress.egressTunnelCounter", 300, pkt8, bytes8)
            
            # h2 to h3
            pkt9, bytes9 = printCounter(p4info_helper, s2, "MyIngress.ingressTunnelCounter", 201)
            writeCounterToFile(s2.name, "MyIngress.ingressTunnelCounter", 201, pkt9, bytes9)
            
            pkt10, bytes10 = printCounter(p4info_helper, s3, "MyIngress.egressTunnelCounter", 201)
            writeCounterToFile(s3.name, "MyIngress.egressTunnelCounter", 201, pkt10, bytes10)
            
            # h3 to h2
            pkt11, bytes11 = printCounter(p4info_helper, s3, "MyIngress.ingressTunnelCounter", 301)
            writeCounterToFile(s3.name, "MyIngress.ingressTunnelCounter", 301, pkt11, bytes11)
            
            pkt12, bytes12 = printCounter(p4info_helper, s2, "MyIngress.egressTunnelCounter", 301)
            writeCounterToFile(s2.name, "MyIngress.egressTunnelCounter", 301, pkt12, bytes12)

    except KeyboardInterrupt:
        print(" Shutting down.")
    except grpc.RpcError as e:
        printGrpcError(e)

    ShutdownAllSwitchConnections()

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='P4Runtime Controller')
    parser.add_argument('--p4info', help='p4info proto in text format from p4c',
                        type=str, action="store", required=False,
                        default='./build/advanced_tunnel.p4.p4info.txt')
    parser.add_argument('--bmv2-json', help='BMv2 JSON file from p4c',
                        type=str, action="store", required=False,
                        default='./build/advanced_tunnel.json')
    args = parser.parse_args()

    if not os.path.exists(args.p4info):
        parser.print_help()
        print("\np4info file not found: %s\nHave you run 'make'?" % args.p4info)
        parser.exit(1)
    if not os.path.exists(args.bmv2_json):
        parser.print_help()
        print("\nBMv2 JSON file not found: %s\nHave you run 'make'?" % args.bmv2_json)
        parser.exit(1)
    main(args.p4info, args.bmv2_json)
