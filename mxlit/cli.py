import sys
import os


def run():
    file = sys.argv[2]

    os.environ["MXLIT_APP"] = file

    os.system("python server.py")