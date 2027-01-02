import importlib
import os
import sys
from urllib.parse import quote
import streamlit as st


def _svg_data_uri(svg: str) -> str:
    return f"url(\"data:image/svg+xml,{quote(svg, safe='')}\")"


def _png_data_uri(b64: str) -> str:
    return f'url("data:image/png;base64,{b64}")'


_PL_MASK_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAMAAABlApw1AAAAAXNSR0IArs4c6QAAAARnQU1BAACx"
    "jwv8YQUAAAMAUExURejo6P39/f39/fz8/Pf39/39/fz8/P39/fPz8/39/f7+/v39/f7+/v39/f7+"
    "/vz8/P39/fT09P39/f7+/v39/f7+/v39/f39/fz8/P7+/v39/f39/f39/fz8/P7+/v7+/v7+/vDw"
    "8P7+/u7u7vb29gAAAAAAAAAAAAAAAAAAMwAAZgAAmQAAzAAA/wAzAAAzMwAzZgAzmQAzzAAz/wBm"
    "AABmMwBmZgBmmQBmzABm/wCZAACZMwCZZgCZmQCZzACZ/wDMAADMMwDMZgDMmQDMzADM/wD/AAD/"
    "MwD/ZgD/mQD/zAD//zMAADMAMzMAZjMAmTMAzDMA/zMzADMzMzMzZjMzmTMzzDMz/zNmADNmMzNm"
    "ZjNmmTNmzDNm/zOZADOZMzOZZjOZmTOZzDOZ/zPMADPMMzPMZjPMmTPMzDPM/zP/ADP/MzP/ZjP/"
    "mTP/zDP//2YAAGYAM2YAZmYAmWYAzGYA/2YzAGYzM2YzZmYzmWYzzGYz/2ZmAGZmM2ZmZmZmmWZm"
    "zGZm/2aZAGaZM2aZZmaZmWaZzGaZ/2bMAGbMM2bMZmbMmWbMzGbM/2b/AGb/M2b/Zmb/mWb/zGb/"
    "/5kAAJkAM5kAZpkAmZkAzJkA/5kzAJkzM5kzZpkzmZkzzJkz/5lmAJlmM5lmZplmmZlmzJlm/5mZ"
    "AJmZM5mZZpmZmZmZzJmZ/5nMAJnMM5nMZpnMmZnMzJnM/5n/AJn/M5n/Zpn/mZn/zJn//8wAAMwA"
    "M8wAZswAmcwAzMwA/8wzAMwzM8wzZswzmcwzzMwz/8xmAMxmM8xmZsxmmcxmzMxm/8yZAMyZM8yZ"
    "ZsyZmcyZzMyZ/8zMAMzMM8zMZszMmczMzMzM/8z/AMz/M8z/Zsz/mcz/zMz///8AAP8AM/8AZv8A"
    "mf8AzP8A//8zAP8zM/8zZv8zmf8zzP8z//9mAP9mM/9mZv9mmf9mzP9m//+ZAP+ZM/+ZZv+Zmf+Z"
    "zP+Z///MAP/MM//MZv/Mmf/MzP/M////AP//M///Zv//mf//zP///4DhGn0AAAAodFJOUxeyaelJ"
    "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"
    "QmCC"
)

_UEFA_MASK_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAMAAABlApw1AAAAAXNSR0IArs4c6QAAAARnQU1BAACx"
    "jwv8YQUAAAMAUExURefn5/39/f39/fz8/P39/fX19fz8/Pz8/P7+/v39/f39/f39/f7+/v39/ff3"
    "9/z8/P39/f7+/vDw8P39/f39/f39/f39/f7+/vz8/P39/f39/fz8/Pz8/P39/f7+/v7+/v7+/vT0"
    "9P7+/uzs7PLy8gAAAAAAAAAAAAAAAAAAMwAAZgAAmQAAzAAA/wAzAAAzMwAzZgAzmQAzzAAz/wBm"
    "AABmMwBmZgBmmQBmzABm/wCZAACZMwCZZgCZmQCZzACZ/wDMAADMMwDMZgDMmQDMzADM/wD/AAD/"
    "MwD/ZgD/mQD/zAD//zMAADMAMzMAZjMAmTMAzDMA/zMzADMzMzMzZjMzmTMzzDMz/zNmADNmMzNm"
    "ZjNmmTNmzDNm/zOZADOZMzOZZjOZmTOZzDOZ/zPMADPMMzPMZjPMmTPMzDPM/zP/ADP/MzP/ZjP/"
    "mTP/zDP//2YAAGYAM2YAZmYAmWYAzGYA/2YzAGYzM2YzZmYzmWYzzGYz/2ZmAGZmM2ZmZmZmmWZm"
    "zGZm/2aZAGaZM2aZZmaZmWaZzGaZ/2bMAGbMM2bMZmbMmWbMzGbM/2b/AGb/M2b/Zmb/mWb/zGb/"
    "/5kAAJkAM5kAZpkAmZkAzJkA/5kzAJkzM5kzZpkzmZkzzJkz/5lmAJlmM5lmZplmmZlmzJlm/5mZ"
    "AJmZM5mZZpmZmZmZzJmZ/5nMAJnMM5nMZpnMmZnMzJnM/5n/AJn/M5n/Zpn/mZn/zJn//8wAAMwA"
    "M8wAZswAmcwAzMwA/8wzAMwzM8wzZswzmcwzzMwz/8xmAMxmM8xmZsxmmcxmzMxm/8yZAMyZM8yZ"
    "ZsyZmcyZzMyZ/8zMAMzMM8zMZszMmczMzMzM/8z/AMz/M8z/Zsz/mcz/zMz///8AAP8AM/8AZv8A"
    "mf8AzP8A//8zAP8zM/8zZv8zmf8zzP8z//9mAP9mM/9mZv9mmf9mzP9m//+ZAP+ZM/+ZZv+Zmf+Z"
    "zP+Z///MAP/MM//MZv/Mmf/MzP/M////AP//M///Zv//mf//zP////+AC4AAAAAodFJOUxazYeuK"
    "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"
)

_UEL_LIGHT_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAALY0lEQVR42t2bbYwV1RnHf+fM3F1Y"
    "iyvFl1oR36Uu2rQiClpLikFjbdWkrFgrTZGmVdyF2qRp45fL/VCTfqgaF2NFa31JbeKmahEhNA2y"
    "2AK+90UxKtiiKKJV6srr3pl5+mGes3t2mHv33t1lcZ1kMrtzz8yc///8n+c8z3NmYGQ2C4RAkPPb"
    "RGAu8AdghbYD+DJwqdcuYBRuRnd/GwOcB/wC+AvwISC6L/faXQ8kwK+AZo8EMxqJOBm4Frgf2OwB"
    "dvt+IAJ+6V1zq/f768Dlo0kNVo+nAOuBPTmgywo60b8FmO/dY7We2+dd8wDwRU9dn/rtGGCvB7gM"
    "xDlkJHr8ul431lNK7O0CvKtqMp9WEj4HzPb+/7MCjHKA++D3ACfpNad6I594bd251cNlCvYgyf6n"
    "3vnndKSkwnXu/HZgh+czGhW8ydi+AH8cLjM4GARMB2YC4/X/DQM8yxGwVVUAcIYek0y7UM/9Lef3"
    "Q0OA9I2CAzJbbfgs/f+fwC59llQhYLN3bkqVdq/pTnEYR21w4ItYk3bMqJMaD5yvP1+ox23AphpG"
    "7A1P1l/Kkbi7dp36k6AEiRSHVcX1gQeQ6xh391QKXpCzSUfrSa95hzcTZJ2gc45XattmJU0yM4Zr"
    "1wrQ2kKD/Ixxfl9GEnwIIIs4U9p5tns+R3nDda929B1ggl7y3QyI7AwQA1/Rtmd67ZLMcdcYOB5g"
    "fStjpZ310s5Mv08H3QSkSGhKRNJOC8JKGpk2rintvE0ZeFqbHqtgAF4Cejwvnt12KmFuFgkyM4CT"
    "/9/3CtsAph7NGVhmAH+SdqabEtFgSKiLAJmp4H9MS2JYjXA8PSQYLgMwaXc36nxtgBl66ZuejUuO"
    "Y3tbSfAdYJLTbm0hSP9ugEswJMQcDqwaLAm2rpHvUvCNrLbCRCJ6ECwJF0kRGyXQmnrz1/Qy5xB7"
    "gBeqAPuPyh6gpUo/n4ql98qL9dllhCOAVT03MqNeEmzdI+/Al4kxNFAmwdLCB0wDeNQQqwoAvurF"
    "A+urTG2ve/05PTMDiJ5/f1IzL4rAxz/kdAzT6UEwNBATIxxRsKysVwl2UCOfgg8QEiyGgBhLg9fp"
    "dXo8zvMDz3vBjFSYAid44bDNKOaZbd3sFDBjmmjAEmMxCAkQOBKAVVKHEmzNDq8S+AIREXPNUp4u"
    "ziRQiT6jUZ3RyNAFMFszI+9i+S16PNGbObIqWZMIXNVCofEOXgYuI2QXAfYAEiwrayXB1iJ7UoeX"
    "Cz7q4WpzJ49JK0Gpi1gv/zfwasYP7AJe9EC5AGqfOkGXBLmgyuUPbkboAujcRCStBKaDLhK+RTA0"
    "EmxV2S9kCo1VwMdcXbiLR6VIaDp7gxYXrzs/cLZX0dmQIcAlQdszDlC8o9FZ5BV3znQSy48omA66"
    "kKGRYCvKfiFTCCqDJ2JuYamCL/V6cH9b59X83NT2bCarA3gL2J0hIDv//zUbR5hllIeDhH4ESCtB"
    "L/iQ1cBxFW3+Th6rAD7xwO7WZzg/8ArwvgJMMklQATgtQ4A7rslLf+sgYZXcwPmmlJpPLgFSxJpO"
    "YrmeM5N05PPBx1xVBbwv263Ayxk/8CHwjwxRm73q0QkeUGf/+6qlvzWS0EzIyp4bON90Evu5Q5rQ"
    "CIYliCzkC1hWWdMPvGAxhAp+KY9XAY/XcfFs/mzgcP17Y4Up8CRtIxmFvKxO1VTKJs0yys/XQEIh"
    "YKUsZjIlxJGQMrEEYwyCcDSGiRpgWAUPIeUoZm4N4LNTl8sLTvDse6Mn+USjQIDJeowz9+jySK24"
    "nbOMshQJPRI+URLSayNiQpopc4oBYVNqTv2dYEhEQoRRWzOIXnpNobrsKxHwHNCtzznPK5B8rOd2"
    "auqbFwLbjP3LgIsQ6uhMB12UuQLLbkWSqipBsPRUngViTC/4dPQtEd2UWSVFLKXe0Rloc5ncNuBf"
    "GT/wjucb3gL+mymDGS/83enNHLWVv0qpjZu7eIqEdwkwqgIwGKS/Ix04FzAYGjnMlOquv2X9wFSt"
    "GItnBm+q5Bs1DSZj688rQbYWBXhKSOQmxtaCz9Y4noMpPkomHjjRk/mGTAg8ES10ZCrIawZduotq"
    "6/PBLCX5o/g/VcS5XoEEzwGerOW0JKOetbXa/6ehLF4pHtiujs/3A1t1+tuWUwZ3172dEzOMKgL8"
    "bM8FMucATWr3a7yFkJYc5azXZbVgtCogLx442St5P+5lgXll8DXDtfpzKAlwo/kC8JGO5jRX3gLe"
    "00WUkzywoZbPnz7Y8h8pBRhNgJzjuyBj75PoW/J2inm1QhF11BGQ5wempUXd3qDqVK+G4E+dcYXy"
    "2agjQLyc3gGe7Em7JRM91hX+jgYCHNAXgQ90VM/zfp+SySI/8SLF5LNAgIvrP/Rqgl/znN7kTPuX"
    "NHYwnxUF+M9xawPn6rlxXg6ANzvACL0IFY4QAb1LWyrr09T7F4AjM4CfGin7PxQE7NA5vlGrRN1e"
    "GRyveHLQA6BDZQKzFbzzA74DdCR9Z6QcYK0ECGWMDG1EHJgrvXPTM87QmcCFwFEc+IJUfdvntfwx"
    "DAQEQNmAUBxUh6yCmUTfcjmkC6eXeM/wX7OZlSGlni0drBL7kd43V+oiIOmtBMUkBDQnDXQ4BYjU"
    "TYJVMJd4mSCa/4/L8RVC+lqs1OsIBQytGANCO7/GMomIBKM45UCzCnPcYkFfejAYLGUS28Q82jGU"
    "+D5gRMCYmjvnQtwrq+QKZJRwEWmJvLvWeEDBp2sb7dxKgZvY44GHhAIh5ZyaoCnp21a72ZLE3E8T"
    "FtGRMlj2EFHgWtp5kBLCEkyNSnD1vWPpe2vMZn7Pa38Mfa/NBoMEH3ngy4wlTPbxJCEbpYilM1VD"
    "nwJKiElXYeZLO9DED/QmIYaQPUQ0cW3ShrEl5tWohEAlP1vlHtcAyDm/y0m/H5BBgg+1QcRYCknE"
    "CmuZYzrYL4IxpfS+1qNeBIwUsaaD+UmZ39FEiOg6gJJgG/heHUoQT/612rTzGRdrrSCuNBsMCN6N"
    "fJkVFgVfxPqDZnJvWsSYEknczn22wPwDGG0iTHr4vV3KPHerHCU42z2S9BWY8Tk2P1AdYZZGhkEm"
    "WOoHPm7jNtvAT3JGPiRixRsw53QHPlPetzlGK27tLOjgumpKSNp4CIOpoATfoY2vNpI5mwP77byB"
    "yo58JfBJmRVUAV8xDsiSQMR9Fc2hjQeXlLRj/Ulwkr9iEFOa69elmi9EjoR+4Nu4rYLNh5R5Ystm"
    "T/YVFnbMgA5GzUEW8VtCrqtgDg/bCcxDHYvpI6CZ9N2go+uQfzZ/mEG6PBYIJJ553m4LLK4Enh3M"
    "MZ30VAM/YCToK8HcwYIqSriGj3iIR7AUMVP7ZpdZOqUZz7nVs1tVEDN939Q2POBrCoVrImEvZRq4"
    "hnUsMyWSqVN7L/8m6dti3XqsZ9+tx28AwdpWRJV4i21kMXsp54KfwBxbI/ia02EDIiV9i6TEgngR"
    "2CbPHASja3FjAO7+OcmyqwiAEnDLMOT2Aa3EdAIJTcQkiK5j9zm8J+wO5rCUclIj+LrqAVkSpB2h"
    "iQXsIQIsgo2EewDW3olRx7Vt2PLWV1StCfcQ0YZJkzTGUiBiud1BK52UnZnUgavuykafY2znXkIW"
    "sJ8E2ELAWaaDsoFE0lD2FN+DD7KQEpAuqizvTclvZAOGaYRYYpbzHq08Qpkl9YEfSnnH9H4w0c5v"
    "5GZEFnKLToVWI7jt5H8lNtj91FA9lrSxSG5GpI1HpZUGvz8jtgl9wY8s5h5p4wLA6DcDszSm76Hv"
    "A8nB7vv0Xm16byOLOUMW8bC00gCH4IuRfuZAvyDIJTq30/+L0KHs7uvS1f0KHjl9OGSbgjdeoeMN"
    "Dvzocaj7LvreIrHCkMt0w1cV1kTIJSxnk6727h/Gym4MHKam9UD6yOFxdv8H1Ye5cypKxx0AAAAA"
    "SUVORK5CYII="
)

_UEL_DARK_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAMxUlEQVR42t2be4xd1XXGf2ufc2fw"
    "TPCLJjHhkToQCLZxaGxScKpYKRVJDVFRa5eIAgpQkeB47KZV+kekanylKlX/aFJhJ2mdV0VEI+Eq"
    "lEBsWTRgQ8COwYjQBJKACY/ycBNcZxjbM3PO2V//uHuPt6/vzNw7MzZ2tjQ6Z/Z57e/ba31r7XXO"
    "hePcJJkkJymXlLU4flFZlrdJ2ibpEUndoX95WZbXJ+flnGpNkrXom1MUxRVVVf2DpF2SDupIeyA5"
    "729D39clnRn6nCR3qpHgJF1clmWfpHsk7dOxbVhSVVXVxuS6byTHX5V0Y3IsO9lBZwDDw8OLJD0l"
    "qWgCXIW+SpJPjq8D6O/vd5J2JuTEds/Q0NCFY1nXSWf6hw8ffk8AKEkjksrk/2ZCJGkFwIEDB+aE"
    "WVc434drJemApHVBW+ykAy1prqSbk/5dTQCaWySklLQoXPP+5Hzf5CqS9KPoXlMd93QKSpyNC733"
    "q5PB7QnHNMH1vx4YGHgt7L8XyIAquW8cr4D/mK7xTycB8V5/AHwAOAugqqpHmwg6xnjC9uWZM2ce"
    "CPsXNR2LLQOsKIofjnH8xBOgI8B82P6Rc86ApQBZlj0JFGHwrQYcr3vezKqwf3EL0jxg3vv/qdVq"
    "PwZg/Xq9tX7f3yAw8f8zJf1f8NN/DH3dVVX9tEns0hYjwN/HCCLpiRbnx/O+k0aaOIa3DvzNnK5b"
    "l9QA9u/fP0vSi2GgOxJi7mgCkbYodjcmJO5vIYDx2r8E0E/u6tLnOH2qJLhJgs+tjtdaFtHLDyj2"
    "zMYy5s6d+5sgetGMzwr7j7Yxhl+G7e8Cc5pcQEAOFAwPN/x/2xczhtimPpZbHa9+8hNCQABfqo8F"
    "iC10cyk9XMKRkLw9bOcAv5dEArXQAQW/PjQ0NPRy6DsvbKsWQvkzdu58Dgye33MRjsuBe9THZVan"
    "nAwJHRGg5QH8p1jgjW2IcxjBY1x1RMt4GCjD/odGBw4vtQiHAnDOvXLaaaftC30LWyi8B/DeP2Qf"
    "+UjZ4LH4KIanYiawdbIkuI5mfkcA3802J86mZATh8Fyh/r+L93rGe/9i2L9ckpnZm977J1sAi/sv"
    "mdnhJgKsOcdwzj0wepm4Mjy7QMwGto58hss7JcF1PPMRfEGF0UWBx7GAX9UvhQwzG3LOPZ7owLuC"
    "uD06DgHPhXO6vPfntfD/DBjk0Bu7AfTX2QUYlzGCMLqoqBCza44tnVqCm9TMN8BnCI/DyKhwdEml"
    "JW4QdSDmA48lyUxz+0XYvss59+4mAqJvPUHv77wiyUbKkS4cFQ5DeCCLJABb1YEluLYFbyzwNUpK"
    "rrWNPLxn06dygJGRkZ1RxLz3lwMMDAw8Bfxvkw641AJCBOiN4thkJQ8YCPbk3bfzE+AqcgbJcMeQ"
    "4NjSLgmuHbOnIXgtwZcjfMK+zN1aRbbk1n8tAbq6up4G9ga/XQrYrFmz3vDe/3cyqwrPr4CoGe9r"
    "EQGixexobJZ4rSKzDezAczXZ1Ehw45r9ahbSPQ74ik/Uvsp31U9um6nMTJIyMxsCdobbLR4cHHxn"
    "IGNnMqtxZn8NvNwkgM1h8nXgiUiebabSrdRsAzvQ1EhwY5r9ahaSjQ2ekmtrGwP4+mjYS303Llje"
    "3tvbe0nY393iua8Av4kryaZ7VIG4R81sIJArANtEMR0kHEWAVpGNgs/ZBpw1ps9/mbtbgE9Faxcw"
    "EnRgWeh7EhgMz43n/dLMKkk9wPmtVo5VVe1o1d8BCVt1G8usTqlVR4uwS3N720ylT7PIN2a+NfiK"
    "Px8HfCpav4g6ACxLZvunTUQ9G8pn5yapsyXpr8+ybEfTNZ2SMIucLSO3scw2U6Vrh7Caw1iPtJp5"
    "OLY6Owq8cBh5AL+R/xwHPIkOjACPBxNeLOmdZuaBx5qIehagu7t7PtAVl73xuPf+WeDp8db/toni"
    "8TZIqGVs0ToupI4iCQ0m1mNmCPEOjLNDguECeMgpyoprJwLfrANVVcV1wdtDkYREHKMpPt8kgD7d"
    "OuceNrMi9f9WbekmCvWTJyS8GUhoJFIlFTmzKDjPQDwdssuj7pJT4imx4GuGwqXX1cY3+5ZFjizL"
    "fggMxbQ4bB8HhoN5H2oRApvF9MEJKkpHLghCZxvYQcGf4DgYrmrkFR7hGrrUOgpU2Cj4xuw7SgYo"
    "2Kp+HPWj4vMEhSLYvn3780mWtzSKnvf+51ETXnjhhdeaCLAk/T0MPDKW/7ds9YaP21d5EM+rZFiw"
    "AjAMHU3kxPmyYXTTa3UOqY1ZSHQgN7MyVHAXA5dIOsPM3pD0GLDYe//C/PnzhyTNBN6TTIoPBPzY"
    "zF4MCyrfJvlYHa/PMoORiVP99laDnrYf3qLFdcE84JKkQCLnXIwS7/bev6NFJHlonPXD+K1sb8zH"
    "s57mQ3jbHXzeEh2IpfJYBXqvcy5LIkAc1w+mq/r7VhAgSdbd3f1cjP1JQvQz7/2vYgpcVdWi5jWC"
    "9/6NGEbb9v+TiYAQsrJQ6t4ZQtr7Jc0xs+GQKr8azn1fs+U453ab2X5JbrzwdzJbQNriuuDMWCd0"
    "zt0bymRpBHCJuW8/EWM83gT4ZBF0MPj3ZaHvbuBlSbOdc+c2LX99Ev91KhOg8G7gBeCZ0Hdp2L5p"
    "ZmVYAM1NgFqwjKeOt/8fdwISHfDAj0L3ByS9LQF2QQDtk75HzGx4ovT3VNGA0ZJW2J5TFMXiCMx7"
    "n74IjYnWf7Wb/p5KBOwGBgBzzi1Lji9q8v/hRDT9KU+AmfmgA6O1gCzLPhQEIqfxLcAR1fT+GWBv"
    "uEa/DRZA0AElOrA0fA43J4kA8S3RQ4l2/NYQIICyLB8M+2eFmT8bOD2pEAPcfyLCX/urwWkkIM/z"
    "15OV3u8D+5vL4FVVnX+iBPBEWkB8zseSld2yZHU4CjjLsmtOlAC2S4AoME1tRipJ5r1fkYjdB4Hl"
    "yTjiWD4oaX4Qz8lP0NxQ/pgGAjKgMBD9nZOQLGYWOOeWJGK3kMYHVXEcRuO1+gzgyilYaGOy6gwj"
    "apMhwI9Wgio8GbN8FxuiBUgdkxCfcXXQnCox+WyMOuDHJ+MGAmMVZiD6+Ccc51LisTAGHXu/vIUs"
    "1sJHD4bhKPCuhxvow6hzI2ASmLWt0hHwijbELZL1YUnzzOz1UA5Tm+Ab7zb6+CI1PsuhBDx4auQU"
    "Rz/fjdbQ+nEcZK+v+Dd6cCgM3HAcoqTG9fRxB3XEeqwdS4jmL+n8oPoTmbUFwk4HrgjJUDZJ8GUC"
    "vmAGuR/i++TsUj+OzQ1rOGIBdWSNEvZN6gN6+GS4SY6Rc4iSHq73azBX54Y2LcFJUjDp7uDj+cR4"
    "ALjGzO4M108GfB5OKJlBzZfc5xwrbQPDEmb1oEUJ9RKY+nG2gZt8wbfoIUfhPUAgwXXxFx1YQhXM"
    "9+oOYnuWuMHs8N7QJgU+znzBfY4Avh+XTpq1vGk/ZnV81cc3XY2bjmG0h9yPcKfbyA3xVs2WEMzf"
    "Szon1AKaP3yYSDcy4M9C4SQLtYOW4Ks1fMl18VctZj6n5L5nYeUFEXz9aCF0LZxQ8d1ZtoGbx7ME"
    "v4ZvY9gYlhDv/ccBfNVBdhe/H1gRLEjjzfxY4H3BfYwDfkxBaiaBkm+O6Q5ruGN9Pc76Md/24r3/"
    "00kmaAZ8VNLbUjc4CvwavjSGz+cU3Lv3ucTs661Dqk0oMMEdtJZvkHPzGO7w7+4MbiAICxJmpsHB"
    "wXm9vb0/TxY8neQQHsjKsryyVqvdLynDzCfu+c+uxrqxwLOPlbaZkfHAT5hppZZgt3PLOJZwHfv5"
    "Nnfh6MfYsycH6O3t/Rgws2lW2/1zYQF1zehwIvg10wO+rVSzLRIOU9DFdTzEJqvjefPe6LNX0XgD"
    "PBi2nfwdDNvlkmaAVVY3r7V8wXWzjsMULcGfwUrXJvi2l8MGUj18RVLnlmotuJ7EHYSFd3GnAfCV"
    "usLn7H8DfG4qBaVRd1hPBirx9FDhUXiPfUTw7nX7WMlGCt8m+I7qAc0kqA/Rwy0cogQcwpXiawAs"
    "WG4hbL00bQWF+FmL52uUrMEaizRmUKPke24fq9hMEd2kU4Y7W3BEYezj6+TcwjAe2EvGxdyukZD+"
    "fhw4N4S/yS5rBbiqqgayLLvTzLzA+Aw7MS4lx1HxPV5nFXdRsL4z8FMp79joDyb6+Bd9Hmk1X2h8"
    "UoJJOqPpF6HT0ZZE2dIa1urzSGv4rlbRlY7nhJTERt1BmBmf1joyHN+XvJmZirL8cJ7nM2h8JjfV"
    "qlNJ4+OpFcAezEHm72eQ77CPT1oHgndcLOFI6ovF3/FUVfWtpl+ETqXFn9TsCin2UVmnTlDtcIJl"
    "L5b8PmiWpNc0/a2QtDCuM8SUy3TTVxU2Q1Ljh45lw/znhTc801V0rUKI/cPGy5Xtzmjra7UJ2/8D"
    "Dq6hRFogFpUAAAAASUVORK5CYII="
)

_UECL_LIGHT_B64 = (
    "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"
)

_UECL_DARK_B64 = (
    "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"
    "AAAAAElFTkSuQmCC"
)

_MARKET_MOVERS_URI = _svg_data_uri(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect x="6" y="8" width="52" height="48" rx="10" fill="#0f172a" stroke="#10b981" stroke-width="3"/>'
    '<polyline points="14,44 26,32 35,38 50,20" fill="none" stroke="#10b981" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'
    '<polyline points="40,20 50,20 50,30" fill="none" stroke="#38bdf8" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_EU_POWER_URI = _svg_data_uri(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<path d="M10 8 C22 4, 42 4, 54 8 L54 32 C54 47, 42 56, 32 61 C22 56, 10 47, 10 32 Z" '
    'fill="#153288" stroke="#eab308" stroke-width="3.2" stroke-linejoin="round"/>'
    '<polygon points="32,12 33.7,15.5 37.5,16 34.7,18.7 35.4,22.5 32,20.7 28.6,22.5 29.3,18.7 26.5,16 30.3,15.5" fill="#facc15"/>'
    '<polygon points="20,16 21.1,18.3 23.6,18.6 21.8,20.4 22.2,22.9 20,21.7 17.8,22.9 18.2,20.4 16.4,18.6 18.9,18.3" fill="#facc15"/>'
    '<polygon points="44,16 45.1,18.3 47.6,18.6 45.8,20.4 46.2,22.9 44,21.7 41.8,22.9 42.2,20.4 40.4,18.6 42.9,18.3" fill="#facc15"/>'
    '<rect x="18" y="36" width="7.2" height="12" rx="1.4" fill="#ffffff"/>'
    '<rect x="28.4" y="27" width="7.2" height="21" rx="1.4" fill="#facc15"/>'
    '<rect x="38.8" y="32" width="7.2" height="16" rx="1.4" fill="#ffffff"/>'
    '</svg>'
)

_FLAG_ICONS = {
    # England flag (St George's Cross)
    "eng": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="10" y="0" width="4" height="18" fill="#ce1124"/>'
        '<rect x="0" y="7" width="24" height="4" fill="#ce1124"/>'
        '</svg>'
    ),
    # Spain flag
    "esp": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="4.5" y="0" fill="#aa151b"/>'
        '<rect width="24" height="9" y="4.5" fill="#f1bf00"/>'
        '<rect width="24" height="4.5" y="13.5" fill="#aa151b"/>'
        '<rect x="5.2" y="6.8" width="2.8" height="4.2" rx="0.8" fill="#aa151b"/>'
        '<circle cx="6.6" cy="6.4" r="1" fill="#c88a00"/>'
        '</svg>'
    ),
    # Italy flag
    "ita": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#009246"/>'
        '<rect width="8" height="18" x="8" fill="#ffffff"/>'
        '<rect width="8" height="18" x="16" fill="#ce2b37"/>'
        '</svg>'
    ),
    # Germany flag
    "ger": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#111111"/>'
        '<rect width="24" height="6" y="6" fill="#dd0000"/>'
        '<rect width="24" height="6" y="12" fill="#ffce00"/>'
        '</svg>'
    ),
    # France flag
    "fra": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#002395"/>'
        '<rect width="8" height="18" x="8" fill="#ffffff"/>'
        '<rect width="8" height="18" x="16" fill="#ed2939"/>'
        '</svg>'
    ),
    # Portugal flag
    "por": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="9.6" height="18" x="0" fill="#006600"/>'
        '<rect width="14.4" height="18" x="9.6" fill="#ff0000"/>'
        '<circle cx="9.6" cy="9" r="3.4" fill="#ffcc00"/>'
        '<rect x="8.1" y="7.1" width="3" height="3.6" rx="0.8" fill="#ffffff" stroke="#d91023" stroke-width="0.9"/>'
        '</svg>'
    ),
    # Belgium flag
    "bel": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#111111"/>'
        '<rect width="8" height="18" x="8" fill="#fdda24"/>'
        '<rect width="8" height="18" x="16" fill="#ef3340"/>'
        '</svg>'
    ),
    # Netherlands flag
    "ned": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ae1c28"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#21468b"/>'
        '</svg>'
    ),
    # Turkey flag
    "tur": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#e30a17"/>'
        '<circle cx="9.2" cy="9" r="4.5" fill="#ffffff"/>'
        '<circle cx="10.4" cy="9" r="3.6" fill="#e30a17"/>'
        '<polygon points="15.2,9 17.1,9.6 15.9,8 15.9,10 17.1,8.4" fill="#ffffff"/>'
        '</svg>'
    ),
    # Greece flag
    "gre": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#0d5eaf"/>'
        '<rect y="2" width="24" height="2" fill="#ffffff"/>'
        '<rect y="6" width="24" height="2" fill="#ffffff"/>'
        '<rect y="10" width="24" height="2" fill="#ffffff"/>'
        '<rect y="14" width="24" height="2" fill="#ffffff"/>'
        '<rect width="10" height="10" fill="#0d5eaf"/>'
        '<rect x="4" width="2" height="10" fill="#ffffff"/>'
        '<rect y="4" width="10" height="2" fill="#ffffff"/>'
        '</svg>'
    ),
    # Czech Republic flag
    "cze": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#ffffff"/>'
        '<rect width="24" height="9" y="9" fill="#d7141a"/>'
        '<polygon points="0,0 12,9 0,18" fill="#11457e"/>'
        '</svg>'
    ),
    # Denmark flag
    "den": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#c60c30"/>'
        '<rect x="7" width="3" height="18" fill="#ffffff"/>'
        '<rect y="7.5" width="24" height="3" fill="#ffffff"/>'
        '</svg>'
    ),
    # Norway flag
    "nor": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ba0c2f"/>'
        '<rect x="6.5" width="4.5" height="18" fill="#ffffff"/>'
        '<rect y="6.75" width="24" height="4.5" fill="#ffffff"/>'
        '<rect x="7.6" width="2.3" height="18" fill="#00205b"/>'
        '<rect y="7.85" width="24" height="2.3" fill="#00205b"/>'
        '</svg>'
    ),
    # Poland flag
    "pol": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#ffffff"/>'
        '<rect width="24" height="9" y="9" fill="#dc143c"/>'
        '</svg>'
    ),
    # Switzerland flag
    "sui": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ff0000"/>'
        '<rect x="10.2" y="3.6" width="3.6" height="10.8" fill="#ffffff"/>'
        '<rect x="6.6" y="7.2" width="10.8" height="3.6" fill="#ffffff"/>'
        '</svg>'
    ),
    # Austria flag
    "aut": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ed2939"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#ed2939"/>'
        '</svg>'
    ),
    # Cyprus flag
    "cyp": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<path d="M5.5 10.6 L8.2 9.4 L11 7.6 L13.8 6.8 L16.2 5.9 L19.4 4.2 L17.3 6.8 L16.1 8.8 L13.3 10.2 L10.2 10.8 L7.1 11.1 Z" fill="#d57800"/>'
        '<path d="M7.5 13.6 Q10 14.9 11.7 13.1" fill="none" stroke="#4e5b31" stroke-width="1.3" stroke-linecap="round"/>'
        '<path d="M16.5 13.6 Q14 14.9 12.3 13.1" fill="none" stroke="#4e5b31" stroke-width="1.3" stroke-linecap="round"/>'
        '</svg>'
    ),
    # Scotland flag (Saltire)
    "sco": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#005eb8"/>'
        '<path d="M0 0 L24 18 M24 0 L0 18" stroke="#ffffff" stroke-width="3.6"/>'
        '</svg>'
    ),
    # Sweden flag
    "swe": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#006aa7"/>'
        '<rect x="7" width="3.6" height="18" fill="#fecc00"/>'
        '<rect y="7.2" width="24" height="3.6" fill="#fecc00"/>'
        '</svg>'
    ),
    # Croatia flag
    "cro": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ff0000"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#171796"/>'
        '<rect x="9.6" y="6.2" width="4.8" height="5.6" rx="0.8" fill="#ffffff" stroke="#ff0000" stroke-width="0.6"/>'
        '<rect x="9.9" y="6.5" width="1.4" height="1.4" fill="#ff0000"/>'
        '<rect x="12.7" y="6.5" width="1.4" height="1.4" fill="#ff0000"/>'
        '<rect x="11.3" y="7.9" width="1.4" height="1.4" fill="#ff0000"/>'
        '<rect x="9.9" y="9.3" width="1.4" height="1.4" fill="#ff0000"/>'
        '<rect x="12.7" y="9.3" width="1.4" height="1.4" fill="#ff0000"/>'
        '</svg>'
    ),
    # Hungary flag
    "hun": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#cd2a3e"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#436f4d"/>'
        '</svg>'
    ),
    # Romania flag
    "rou": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#002b7f"/>'
        '<rect width="8" height="18" x="8" fill="#fcd116"/>'
        '<rect width="8" height="18" x="16" fill="#ce1126"/>'
        '</svg>'
    ),
    # Ukraine flag
    "ukr": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#005bbb"/>'
        '<rect width="24" height="9" y="9" fill="#ffd500"/>'
        '</svg>'
    ),
    # Israel flag
    "isr": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect width="24" height="2.6" y="1.6" fill="#0038b8"/>'
        '<rect width="24" height="2.6" y="13.8" fill="#0038b8"/>'
        '<polygon points="12,5.6 15,10.8 9,10.8" fill="none" stroke="#0038b8" stroke-width="0.9"/>'
        '<polygon points="12,12.4 15,7.2 9,7.2" fill="none" stroke="#0038b8" stroke-width="0.9"/>'
        '</svg>'
    ),
    # Slovenia flag
    "svn": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ffffff"/>'
        '<rect width="24" height="6" y="6" fill="#005ce6"/>'
        '<rect width="24" height="6" y="12" fill="#ed1c24"/>'
        '<path d="M4.2 4.2 H7.2 V7.0 Q5.7 8.4 4.2 7.0 Z" fill="#005ce6" stroke="#ffffff" stroke-width="0.4"/>'
        '<path d="M4.6 6.8 L5.3 5.6 L5.7 6.2 L6.1 5.2 L6.8 6.8 Z" fill="#ffffff"/>'
        '</svg>'
    ),
    # Bulgaria flag
    "bul": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ffffff"/>'
        '<rect width="24" height="6" y="6" fill="#00966e"/>'
        '<rect width="24" height="6" y="12" fill="#d62612"/>'
        '</svg>'
    ),
    # Azerbaijan flag
    "aze": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#00b5e2"/>'
        '<rect width="24" height="6" y="6" fill="#ef3340"/>'
        '<rect width="24" height="6" y="12" fill="#509e2f"/>'
        '<circle cx="11.4" cy="9" r="2.2" fill="#ffffff"/>'
        '<circle cx="12.0" cy="9" r="1.75" fill="#ef3340"/>'
        '<polygon points="13.7,7.7 14.0,8.5 14.9,8.5 14.2,9.0 14.5,9.8 13.7,9.3 13.0,9.8 13.3,9.0 12.6,8.5 13.4,8.5" fill="#ffffff"/>'
        '</svg>'
    ),
    # Serbia flag
    "srb": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#c6363c"/>'
        '<rect width="24" height="6" y="6" fill="#0c4076"/>'
        '<rect width="24" height="6" y="12" fill="#ffffff"/>'
        '<path d="M6.2 5.4 H10.0 V9.8 Q8.1 11.7 6.2 9.8 Z" fill="#c6363c" stroke="#edb92e" stroke-width="0.6"/>'
        '<rect x="7.5" y="6.8" width="1.2" height="3.0" fill="#ffffff"/>'
        '<rect x="6.7" y="7.8" width="2.8" height="1.0" fill="#ffffff"/>'
        '</svg>'
    ),
    # Slovakia flag
    "svk": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ffffff"/>'
        '<rect width="24" height="6" y="6" fill="#0b4ea2"/>'
        '<rect width="24" height="6" y="12" fill="#ee1c25"/>'
        '<path d="M5.4 5.0 H9.6 V9.2 Q7.5 11.4 5.4 9.2 Z" fill="#ee1c25" stroke="#ffffff" stroke-width="0.6"/>'
        '<rect x="7.1" y="5.9" width="0.8" height="3.5" fill="#ffffff"/>'
        '<rect x="6.4" y="6.6" width="2.2" height="0.65" fill="#ffffff"/>'
        '<rect x="6.2" y="7.7" width="2.6" height="0.65" fill="#ffffff"/>'
        '<path d="M5.9 9.7 Q7.5 8.5 9.1 9.7 Q7.5 11.0 5.9 9.7 Z" fill="#0b4ea2"/>'
        '</svg>'
    ),
    # Iceland flag
    "isl": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#02529c"/>'
        '<rect x="6.5" width="4.4" height="18" fill="#ffffff"/>'
        '<rect y="6.8" width="24" height="4.4" fill="#ffffff"/>'
        '<rect x="7.6" width="2.2" height="18" fill="#dc1e35"/>'
        '<rect y="7.9" width="24" height="2.2" fill="#dc1e35"/>'
        '</svg>'
    ),
    # Ireland flag
    "irl": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#169b62"/>'
        '<rect width="8" height="18" x="8" fill="#ffffff"/>'
        '<rect width="8" height="18" x="16" fill="#ff883e"/>'
        '</svg>'
    ),
    # Finland flag
    "fin": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="6.5" width="4" height="18" fill="#003580"/>'
        '<rect y="7" width="24" height="4" fill="#003580"/>'
        '</svg>'
    ),
    # Armenia flag
    "arm": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#d90012"/>'
        '<rect width="24" height="6" y="6" fill="#0033a0"/>'
        '<rect width="24" height="6" y="12" fill="#f2a800"/>'
        '</svg>'
    ),
    # Kosovo flag
    "kos": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#244aa5"/>'
        '<path d="M12.2 6.2 L14.4 8.0 L13.8 11.4 L11.4 13.0 L9.6 10.6 L10.2 7.8 Z" fill="#d0a650"/>'
        '<g fill="#ffffff">'
        '<circle cx="7.4" cy="4.8" r="0.65"/><circle cx="9.2" cy="4.1" r="0.65"/><circle cx="11.1" cy="3.8" r="0.65"/>'
        '<circle cx="12.9" cy="3.8" r="0.65"/><circle cx="14.8" cy="4.1" r="0.65"/><circle cx="16.6" cy="4.8" r="0.65"/>'
        '</g>'
        '</svg>'
    ),
    # Bosnia and Herzegovina flag
    "bih": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#002395"/>'
        '<polygon points="6,0 20,0 20,18" fill="#fecb00"/>'
        '<g fill="#ffffff">'
        '<circle cx="5.2" cy="1.6" r="0.85"/><circle cx="7.5" cy="4.5" r="0.85"/><circle cx="9.8" cy="7.4" r="0.85"/>'
        '<circle cx="12.1" cy="10.3" r="0.85"/><circle cx="14.4" cy="13.2" r="0.85"/><circle cx="16.7" cy="16.1" r="0.85"/>'
        '</g>'
        '</svg>'
    ),
    # Kazakhstan flag
    "kaz": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#00afca"/>'
        '<rect x="1.2" y="1.5" width="1.6" height="15" rx="0.4" fill="#fec50c"/>'
        '<circle cx="12.8" cy="8.4" r="3.1" fill="#fec50c"/>'
        '<path d="M8.8 11.4 Q12.8 13.8 16.8 11.4 Q12.8 15.2 8.8 11.4 Z" fill="#fec50c"/>'
        '</svg>'
    ),
    # Latvia flag
    "lva": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#9e3039"/>'
        '<rect y="7.2" width="24" height="3.6" fill="#ffffff"/>'
        '</svg>'
    ),
    # Albania flag
    "alb": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#e41e20"/>'
        '<g fill="#111111">'
        '<path d="M12 4.2 L13.4 3.4 L14.1 4.4 L13.2 5.4 L13.8 6.8 L16.9 5.3 L16.3 8.0 L17.3 9.2 L14.0 10.6 L14.8 13.1 L13.2 12.1 L12 14.4 L10.8 12.1 L9.2 13.1 L10.0 10.6 L6.7 9.2 L7.7 8.0 L7.1 5.3 L10.2 6.8 L10.8 5.4 L9.9 4.4 L10.6 3.4 Z"/>'
        '</g>'
        '</svg>'
    ),
    # North Macedonia flag
    "mkd": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#d20000"/>'
        '<g fill="#ffe600">'
        '<polygon points="10.8,0 13.2,0 12,9"/>'
        '<polygon points="10.8,18 13.2,18 12,9"/>'
        '<polygon points="0,7.6 0,10.4 12,9"/>'
        '<polygon points="24,7.6 24,10.4 12,9"/>'
        '<polygon points="0,0 3.6,0 12,9"/>'
        '<polygon points="20.4,0 24,0 12,9"/>'
        '<polygon points="0,18 3.6,18 12,9"/>'
        '<polygon points="20.4,18 24,18 12,9"/>'
        '</g>'
        '<circle cx="12" cy="9" r="3.4" fill="#d20000"/>'
        '<circle cx="12" cy="9" r="2.6" fill="#ffe600"/>'
        '</svg>'
    ),
    # Lithuania flag
    "ltu": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#fdb913"/>'
        '<rect width="24" height="6" y="6" fill="#006a44"/>'
        '<rect width="24" height="6" y="12" fill="#c1272d"/>'
        '</svg>'
    ),
    # Moldova flag
    "mda": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#0046ae"/>'
        '<rect width="8" height="18" x="8" fill="#ffd200"/>'
        '<rect width="8" height="18" x="16" fill="#cc092f"/>'
        '<path d="M10.4 6.6 H13.6 V10.1 L12 11.7 L10.4 10.1 Z" fill="#8b5a2b"/>'
        '<circle cx="12" cy="8.9" r="0.9" fill="#cc092f"/>'
        '</svg>'
    ),
    # Estonia flag
    "est": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#0072ce"/>'
        '<rect width="24" height="6" y="6" fill="#000000"/>'
        '<rect width="24" height="6" y="12" fill="#ffffff"/>'
        '</svg>'
    ),
    # Georgia flag
    "geo": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="10" width="4" height="18" fill="#ff0000"/>'
        '<rect y="7" width="24" height="4" fill="#ff0000"/>'
        '<g fill="#ff0000">'
        '<rect x="4.3" y="1.7" width="1.4" height="3.6"/><rect x="3.2" y="2.8" width="3.6" height="1.4"/>'
        '<rect x="18.3" y="1.7" width="1.4" height="3.6"/><rect x="17.2" y="2.8" width="3.6" height="1.4"/>'
        '<rect x="4.3" y="12.7" width="1.4" height="3.6"/><rect x="3.2" y="13.8" width="3.6" height="1.4"/>'
        '<rect x="18.3" y="12.7" width="1.4" height="3.6"/><rect x="17.2" y="13.8" width="3.6" height="1.4"/>'
        '</g></svg>'
    ),
    # Northern Ireland flag (Ulster Banner)
    "nir": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="10" width="4" height="18" fill="#d91023"/>'
        '<rect y="7" width="24" height="4" fill="#d91023"/>'
        '<polygon points="12,5 13.4,7.8 16.5,7.8 14,9.6 15,12.6 12,10.8 9,12.6 10,9.6 7.5,7.8 10.6,7.8" fill="#ffffff" stroke="#d91023" stroke-width="0.4"/>'
        '<rect x="11.2" y="7.5" width="1.6" height="3" fill="#d91023"/>'
        '</svg>'
    ),
    # Montenegro flag
    "mne": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#d4af37"/>'
        '<rect x="1.3" y="1.3" width="21.4" height="15.4" fill="#c40308"/>'
        '<path d="M12 5.2 L13.8 6.4 L16 5.8 L14.8 9 L15.6 11.8 L12 13 L8.4 11.8 L9.2 9 L8 5.8 L10.2 6.4 Z" fill="#d4af37"/>'
        '<rect x="10.7" y="7.8" width="2.6" height="3" fill="#2a6cb8"/>'
        '</svg>'
    ),
    # Wales flag
    "wal": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#ffffff"/>'
        '<rect width="24" height="9" y="9" fill="#00ab39"/>'
        '<path d="M5.5 11.5 L7.5 6.8 L10.5 7.4 L12.5 5.2 L15 6.8 L18.5 5.8 L17.4 9.5 L18.6 12.2 L15.2 11.4 L13.2 13 L10.2 11.6 L7.6 13.2 Z" fill="#d30731"/>'
        '</svg>'
    ),
    # Malta flag
    "mlt": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="12" height="18" x="0" fill="#ffffff"/>'
        '<rect width="12" height="18" x="12" fill="#cf142b"/>'
        '<path d="M3.2 1.8 H4.8 V3.2 H6.2 V4.8 H4.8 V6.2 H3.2 V4.8 H1.8 V3.2 H3.2 Z" fill="#c0c0c0" stroke="#cf142b" stroke-width="0.45"/>'
        '</svg>'
    ),
    # Faroe Islands flag
    "fro": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="6" width="5" height="18" fill="#005eb8"/>'
        '<rect y="6.5" width="24" height="5" fill="#005eb8"/>'
        '<rect x="7.3" width="2.4" height="18" fill="#ed2939"/>'
        '<rect y="7.8" width="24" height="2.4" fill="#ed2939"/>'
        '</svg>'
    ),
    # Luxembourg flag
    "lux": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ea141d"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#51adfb"/>'
        '</svg>'
    ),
    # Andorra flag
    "and": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#10069f"/>'
        '<rect width="8" height="18" x="8" fill="#fedd00"/>'
        '<rect width="8" height="18" x="16" fill="#d50032"/>'
        '<path d="M10.2 6.8 H13.8 V10.2 L12 11.8 L10.2 10.2 Z" fill="#d50032" stroke="#8b5a2b" stroke-width="0.6"/>'
        '<rect x="10.8" y="7.3" width="1.2" height="1.5" fill="#fedd00"/>'
        '<rect x="12" y="8.8" width="1.2" height="1.4" fill="#fedd00"/>'
        '</svg>'
    ),
    # Gibraltar flag
    "gib": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="12" y="0" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#da000c"/>'
        '<rect x="8.2" y="6.8" width="7.6" height="5.2" fill="#da000c"/>'
        '<rect x="8.2" y="5.2" width="1.8" height="2" fill="#da000c"/>'
        '<rect x="11.1" y="4.2" width="1.8" height="3" fill="#da000c"/>'
        '<rect x="14" y="5.2" width="1.8" height="2" fill="#da000c"/>'
        '<rect x="11.4" y="10.5" width="1.2" height="4.5" fill="#f8d80e"/>'
        '<circle cx="12" cy="15.3" r="1.1" fill="#f8d80e"/>'
        '</svg>'
    ),
    # San Marino flag
    "smr": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#ffffff"/>'
        '<rect width="24" height="9" y="9" fill="#5eb6e4"/>'
        '<ellipse cx="12" cy="9" rx="2.4" ry="2.8" fill="#4f9a3f" stroke="#d4af37" stroke-width="0.6"/>'
        '<rect x="11.1" y="7.8" width="1.8" height="2.2" fill="#ffffff"/>'
        '</svg>'
    ),
}

_PAGE_ICONS = [
    ("FPL_Player_Matrix", "pl"),
    ("FPL_Player_Stats", "pl"),
    ("FPL_Team_Stats", "pl"),
    ("FPL_Players_Form", "pl"),
    ("FPL_Ownership_Analysis", "pl"),
    ("FPL_Transfer_Room", "pl"),
    ("UCL_Main_Info", "uefa"),
    ("UEFA_Predictor", "uefa"),
    ("UCL_Transfer_Room", "uefa"),
    ("Champions_League", "ucl_cup"),
    ("Europa_League", "uel_cup"),
    ("Conference_League", "uecl_cup"),
    ("European_Power_Rankings", "eu_power"),
    ("Market_Movers", "market_movers"),
    ("Premier_League", "eng"),
    ("Championship", "eng"),
    ("League_One", "eng"),
    ("LaLiga", "esp"),
    ("LaLiga2", "esp"),
    ("Serie_A", "ita"),
    ("Serie_B", "ita"),
    ("Bundesliga", "ger"),
    ("2._Bundesliga", "ger"),
    ("Bundesliga_2", "ger"),
    ("3._Liga", "ger"),
    ("Ligue_1", "fra"),
    ("Ligue_2", "fra"),
    ("Liga_Portugal", "por"),
    ("Jupiler_Pro_League", "bel"),
    ("Eredivisie", "ned"),
    ("League_Two", "eng"),
    ("Super_Lig", "tur"),
    ("Super_League", "gre"),
    ("Chance_Liga", "cze"),
    ("Superliga", "den"),
    ("Eliteserien", "nor"),
    ("Ekstraklasa", "pol"),
    ("Swiss_Super_League", "sui"),
    ("Austrian_Bundesliga", "aut"),
    ("Cyprus_League", "cyp"),
    ("Premiership", "sco"),
    ("Allsvenskan", "swe"),
    ("HNL", "cro"),
    ("NB_I", "hun"),
    ("Romanian_Superliga", "rou"),
    ("Ukrainian_Premier_League", "ukr"),
    ("Ligat_Ha_Al", "isr"),
    ("Prva_Liga", "svn"),
    ("efbet_League", "bul"),
    ("Azerbaijan_Premier_League", "aze"),
    ("Serbian_Super_Liga", "srb"),
    ("Slovakia_Nike_Liga", "svk"),
    ("Besta_deild_karla", "isl"),
    ("Ireland_Premier_Division", "irl"),
    ("Veikkausliiga", "fin"),
    ("Armenia_Premier_League", "arm"),
    ("Kosovo_Superliga", "kos"),
    ("WWIN_Liga_BiH", "bih"),
    ("Kazakhstan_Premier_League", "kaz"),
    ("Virsliga", "lva"),
    ("Abissnet_Superiore", "alb"),
    ("1._MFL", "mkd"),
    ("Toplyga", "ltu"),
    ("Moldova_Super_Liga", "mda"),
    ("Meistriliiga", "est"),
    ("Erovnuli_Liga", "geo"),
    ("NIFL_Premiership", "nir"),
    ("Prva_Crnogorska_Liga", "mne"),
    ("Cymru_Premier", "wal"),
    ("Malta_Premier_League", "mlt"),
    ("Faroe_Islands_Premier_League", "fro"),
    ("BGL_Ligue", "lux"),
    ("Andorra_Primera_Divisio", "and"),
    ("Gibraltar_National_League", "gib"),
    ("Campionato_Sammarinese", "smr"),
]

_PL_FIRST_SELECTORS = (
    '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"]::before,'
    'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"]::before,'
    'a[data-testid="stSidebarNavLink"][href="/"]::before'
)
_PL_FIRST_TEXT_SELECTORS = (
    '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"] > span,'
    'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"] > span,'
    'a[data-testid="stSidebarNavLink"][href="/"] > span'
)
_PL_FIRST_TEXT_AFTER_SELECTORS = (
    '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"]::after,'
    'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"]::after,'
    'a[data-testid="stSidebarNavLink"][href="/"]::after'
)
_PL_FIRST_TEXT_AFTER_ACTIVE_SELECTORS = (
    '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"][aria-current="page"]::after,'
    'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"][aria-current="page"]::after,'
    'a[data-testid="stSidebarNavLink"][href="/"][aria-current="page"]::after'
)


def _slug_selectors(slug: str) -> str:
    return (
        f'a[data-testid="stSidebarNavLink"][href$="/{slug}" i]::before,'
        f'a[data-testid="stSidebarNavLink"][href*="/{slug}?" i]::before,'
        f'a[data-testid="stSidebarNavLink"][href*="/{slug}#" i]::before'
    )


def _emblem_mask_rule(selectors: str, uri: str, color: str = "var(--text-color, currentColor)") -> str:
    return (
        f"{selectors} {{"
        f" height: 18px; border-radius: 0; box-shadow: none;"
        f" background-image: none; background-color: {color};"
        f" -webkit-mask-image: {uri}; mask-image: {uri};"
        f" -webkit-mask-size: contain; mask-size: contain;"
        f" -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat;"
        f" -webkit-mask-position: center; mask-position: center;"
        f" }}"
    )


def _emblem_image_rule(selectors: str, uri: str) -> str:
    return (
        f"{selectors} {{"
        f" height: 18px; border-radius: 0; box-shadow: none;"
        f" background-color: transparent; background-size: contain;"
        f" background-image: {uri};"
        f" }}"
    )


def _build_css(theme: str = "auto") -> str:
    pl_uri = _png_data_uri(_PL_MASK_B64)
    uefa_uri = _png_data_uri(_UEFA_MASK_B64)
    uel_light_uri = _png_data_uri(_UEL_LIGHT_B64)
    uel_dark_uri = _png_data_uri(_UEL_DARK_B64)
    uecl_light_uri = _png_data_uri(_UECL_LIGHT_B64)
    uecl_dark_uri = _png_data_uri(_UECL_DARK_B64)

    tournament_masks = {
        "pl": pl_uri,
        "uefa": uefa_uri,
    }

    rules = [
        'a[data-testid="stSidebarNavLink"] { display: flex !important; align-items: center !important; min-height: 32px !important; height: 32px !important; padding-top: 0 !important; padding-bottom: 0 !important; }',
        (
            'a[data-testid="stSidebarNavLink"]::before {'
            ' content: ""; display: inline-block; width: 18px; height: 13.5px; min-width: 18px;'
            ' border-radius: 2.5px; margin-right: 7px; background-size: cover;'
            ' background-position: center; background-repeat: no-repeat;'
            ' box-shadow: 0 0 0 0.6px rgba(128, 128, 128, 0.35); flex-shrink: 0; }'
        ),
        f"{_PL_FIRST_TEXT_SELECTORS} {{ display: none !important; }}",
        (
            f'{_PL_FIRST_TEXT_AFTER_SELECTORS} {{'
            f' content: "FPL Main Hub"; display: block; flex: 1 1 auto; min-width: 0;'
            f' font-family: inherit; font-size: 0.875rem; font-weight: 400;'
            f' color: inherit; line-height: 1.4; white-space: nowrap;'
            f' overflow: hidden; text-overflow: ellipsis; }}'
        ),
        f"{_PL_FIRST_TEXT_AFTER_ACTIVE_SELECTORS} {{ font-weight: 600 !important; }}",
    ]

    grouped_selectors: dict[str, list[str]] = {"pl": [_PL_FIRST_SELECTORS]}
    for slug, icon_key in _PAGE_ICONS:
        grouped_selectors.setdefault(icon_key, []).append(_slug_selectors(slug))

    dark_overrides: list[str] = []
    for icon_key, sel_list in grouped_selectors.items():
        selectors = ",".join(sel_list)
        if icon_key in tournament_masks:
            rules.append(_emblem_mask_rule(selectors, tournament_masks[icon_key]))
        elif icon_key == "ucl_cup":
            color = "#60a5fa" if theme == "dark" else "#1d4ed8"
            rules.append(_emblem_mask_rule(selectors, uefa_uri, color=color))
            if theme == "auto":
                dark_overrides.append(f"  {selectors} {{ background-color: #60a5fa; }}")
        elif icon_key == "uel_cup":
            uri = uel_dark_uri if theme == "dark" else uel_light_uri
            rules.append(_emblem_image_rule(selectors, uri))
            if theme == "auto":
                dark_overrides.append(f"  {selectors} {{ background-image: {uel_dark_uri}; }}")
        elif icon_key == "uecl_cup":
            uri = uecl_dark_uri if theme == "dark" else uecl_light_uri
            rules.append(_emblem_image_rule(selectors, uri))
            if theme == "auto":
                dark_overrides.append(f"  {selectors} {{ background-image: {uecl_dark_uri}; }}")
        elif icon_key == "eu_power":
            rules.append(_emblem_image_rule(selectors, _EU_POWER_URI))
        elif icon_key == "market_movers":
            rules.append(_emblem_image_rule(selectors, _MARKET_MOVERS_URI))
        else:
            rules.append(f"{selectors} {{ background-image: {_FLAG_ICONS[icon_key]}; }}")

    if dark_overrides:
        rules.append("@media (prefers-color-scheme: dark) {\n" + "\n".join(dark_overrides) + "\n}")

    return "<style>\n" + "\n".join(rules) + "\n</style>"


try:
    _LOADED_MTIME = os.path.getmtime(__file__)
except OSError:
    _LOADED_MTIME = 0.0

_SIDEBAR_ICONS_CSS_LIGHT = _build_css("light")
_SIDEBAR_ICONS_CSS_DARK = _build_css("dark")
_SIDEBAR_ICONS_CSS_AUTO = _build_css("auto")
_SIDEBAR_ICONS_CSS = _SIDEBAR_ICONS_CSS_AUTO


def inject_sidebar_icons() -> None:
    """Inject cross-platform official tournament logos and country flags into the Streamlit sidebar."""
    try:
        cur_mtime = os.path.getmtime(__file__)
    except OSError:
        cur_mtime = _LOADED_MTIME
    if cur_mtime != _LOADED_MTIME:
        mod = importlib.reload(sys.modules[__name__])
        mod.inject_sidebar_icons()
        return
    theme_type = None
    try:
        theme_obj = getattr(getattr(st, "context", None), "theme", None)
        theme_type = getattr(theme_obj, "type", None)
    except Exception:
        theme_type = None
    if theme_type == "dark":
        css = _SIDEBAR_ICONS_CSS_DARK
    elif theme_type == "light":
        css = _SIDEBAR_ICONS_CSS_LIGHT
    else:
        css = _SIDEBAR_ICONS_CSS_AUTO
    st.html(css)
