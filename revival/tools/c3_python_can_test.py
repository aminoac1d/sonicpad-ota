import sys
import can

print("python-can", getattr(can, "__version__", "?"))
print("VALID_INTERFACES", getattr(can.interfaces, "VALID_INTERFACES", "?"))
bus1 = can.Bus(channel="c3-test", interface="virtual")
bus2 = can.Bus(channel="c3-test", interface="virtual")
msg = can.Message(arbitration_id=0x123, data=[1, 2, 3, 4], is_extended_id=False)
bus1.send(msg)
recv = bus2.recv(timeout=1.0)
print("sent", msg)
print("received", recv)
print("match", recv is not None and recv.arbitration_id == 0x123 and list(recv.data) == [1, 2, 3, 4])
bus1.shutdown()
bus2.shutdown()
