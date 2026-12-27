import sys

# Read by comtypes when it is first imported. Multithreaded, because WinRT's async calls raise
# wrong-thread errors inside a single-threaded apartment.
sys.coinit_flags = 0
