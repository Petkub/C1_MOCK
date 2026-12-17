ข้อสอบจำลองภาคปฏิบัติ สอวน. คอมพิวเตอร์ ค่าย 1 — 15 ชุด ชุดละ 6 ข้อ (3 ชั่วโมง 600 คะแนน)
===========================================================================

โครงสร้างโฟลเดอร์ (ตั้งแต่ v3.0 โจทย์แต่ละข้อมีโฟลเดอร์ของตัวเอง)
  Guide.pdf        คู่มือการใช้ข้อสอบจำลอง (ติดตั้ง ตรวจ คะแนน ส่งผลให้ผู้สอน อัปเดต)
  Mock_01 ... Mock_15                 โฟลเดอร์ของแต่ละชุด
  Mock_03/                            ตัวอย่าง: ชุดที่ 3
      Mock_03.pdf                     โจทย์ทั้งชุด (หน้าปก + 6 ข้อ) ใช้ฝึกจับเวลา 3 ชั่วโมงเหมือนสอบจริง
      Makefile, judge.bat             ตรวจทั้งชุด หรือทีละข้อ (make 5 / judge 5)
      1/ 2/ ... 6/                    โฟลเดอร์ของแต่ละข้อ
      5/
          M03-5.cpp                   ไฟล์คำตอบข้อ 5 (เริ่มต้นเป็นไฟล์ว่าง เขียน code ลงไฟล์นี้ได้เลย)
          5_<ชื่อโจทย์ภาษาอังกฤษ>.pdf     โจทย์ข้อนี้ข้อเดียว
      old/                            (มีเฉพาะเมื่อโจทย์ถูกเอาออกจากชุด: ไฟล์ที่คุณเขียนไว้ของโจทย์นั้นเก็บไว้ที่นี่)
  Judge            ตัวตรวจและชุดทดสอบ (ไม่ต้องแก้อะไรในโฟลเดอร์นี้)
  อย่าเปลี่ยนชื่อโฟลเดอร์หรือไฟล์ .cpp (judge ดูว่าเป็นข้อไหนจากชื่อไฟล์ M03-5.cpp หรือจากโฟลเดอร์ Mock_03/5)

ถ้าเคยมีชุดเก่า (v2 หรือเก่ากว่า: Mock_1 ... Mock_15 ชุดละ 8 ข้อ ที่มี 1.cpp ... 8.cpp): ตั้งแต่ v3.1 ชุดหนึ่งมี 6 ข้อ
  และจัดโจทย์ในแต่ละชุดใหม่ ตอนอัปเดต ไฟล์ที่คุณเขียนไว้จะย้ายตามโจทย์ข้อนั้นไปยังชุดและข้อใหม่ให้เอง (ดูจากชื่อโจทย์
  ภาษาอังกฤษ เช่น Mock_1/3.cpp -> Mock_05/2/M05-2.cpp) โจทย์ที่ไม่อยู่ในชุดใดแล้ว ไฟล์ของคุณจะเก็บไว้ที่
  Mock_KK/old/<ข้อเดิม>_<ชื่อโจทย์>.cpp (เช่น Mock_01/old/5_PerfectAndAmicableNumbers.cpp) judge พิมพ์ทุกการย้ายให้ดู
  ไม่มีไฟล์ใดถูกลบหรือเขียนทับ โฟลเดอร์ Mock_1 ... Mock_9 เดิมที่ไม่เหลืออะไรของคุณจะถูกเอาออก
  ถ้ายังมีไฟล์อื่นของคุณอยู่จะคงไว้พร้อมไฟล์ README_MOVED.txt

วิธีตรวจ (ต้องมี Python 3.7+ และ g++) — เลือกวิธีที่สะดวก
  ก) VS Code (ง่ายที่สุด): File > Open Folder... เลือกโฟลเดอร์ Mock_Test (ไม่ใช่โฟลเดอร์ของชุด)
     ต้องเป็นโฟลเดอร์ที่มี Judge อยู่ข้างในทันที (ถ้ามี Mock_Test ซ้อนอยู่ใน Mock_Test ให้เลือกอันข้างใน)
     ถ้ากด Ctrl+Shift+B แล้วขึ้นรายการ g++ / gcc ให้เลือกแทนการตรวจ แปลว่าเปิดผิดโฟลเดอร์
     เปิดไฟล์ที่ทำ เช่น Mock_03/5/M03-5.cpp แล้วกด Ctrl+Shift+B (Mac: Cmd+Shift+B) = ตรวจข้อนั้น
     ตรวจทั้งชุด: Terminal > Run Task... > Judge whole set
  ข) terminal ในโฟลเดอร์ชุดที่ทำ (เช่น cd Mock_03)
       Linux / macOS     make          (ทั้งชุด)     make 5          (เฉพาะข้อ 5)
       Windows           judge         (ทั้งชุด)     judge 5         (PowerShell: .\judge 5)
     หรือดับเบิลคลิก judge.bat ในโฟลเดอร์ชุดนั้น (Windows) เพื่อตรวจทั้งชุด
     (ถ้าไม่มีคำสั่ง make: Linux ใช้ sudo apt install make · macOS มากับ xcode-select --install)
  ค) เรียก judge ตรง ๆ (ทุกระบบ):  ในโฟลเดอร์ชุด  python3 ../Judge/judge.py 5
                                  ในโฟลเดอร์ของข้อ  python3 ../../Judge/judge.py
     Windows ใช้ python แทน python3

macOS (ทำครั้งเดียว)
  - ติดตั้ง compiler + Python:  xcode-select --install
  - g++ บน Mac คือ clang ซึ่งไม่มี <bits/stdc++.h>  judge จัดการให้เองแล้ว (ใช้ Judge/include)
    แต่ถ้าจะ compile เองด้วย g++ หรือใน VS Code ให้ติดตั้ง header นี้ครั้งเดียว (ในโฟลเดอร์ Mock_Test):
      sudo mkdir -p /usr/local/include/bits
      sudo cp Judge/include/bits/stdc++.h /usr/local/include/bits/

ตัวเลือกเพิ่มเติม: --tl 2 (เวลาต่อชุดทดสอบ) --ml 128 (หน่วยความจำ MB, ปกติ 64) --stop (หยุดที่ชุดแรกที่ผิด) --ascii --no-color
ดูรายชื่อโจทย์ทั้งหมด: python3 ../Judge/judge.py --list
ถ้าคัดลอกไฟล์ไปที่อื่น ให้คงชื่อ M03-5.cpp ไว้ (judge ดูว่าเป็นข้อไหนจากชื่อไฟล์) หรือระบุเอง: python3 <path>/Judge/judge.py x.cpp 3-5

คะแนน: ข้อละ 100 (ทั้งชุด 600) คิดตามสัดส่วนชุดทดสอบที่ผ่าน
ชุดทดสอบ 3–6 ชุดแรกของแต่ละข้อคือตัวอย่างในโจทย์

ความคืบหน้า: ทุกครั้งที่ตรวจ judge บันทึกคะแนนดีที่สุดของแต่ละข้อไว้ใน Judge/progress.json (ได้ 100 ครั้งแรกจะขึ้นว่า First 100 on this problem!)

Reports to your teacher (Discord) and code copies
  The first time you judge on a computer, the judge asks for the student code your teacher gave you
  (<name>-XXXX; press Enter to skip if you have none yet). In VS Code, click into the terminal panel before typing.
  Then it asks two separate questions:
    1) Send your scores to your teacher? (answer y to get messages in your own Discord channel)
    2) Keep a copy of your code with your teacher? (to move to another computer; n is fine, scores are still sent)
  One login per computer, for every package (C1_Practice, C1_Mock, C2_Practice, C2_Mock; file ~/.config/stupidgrader/student.json,
  Windows: %APPDATA%\stupidgrader\student.json).
  What is sent: your student code, the problem, the score, the result of each test (e.g. AAAW), the run number,
  the time, a checksum of your file, and the code of that problem only when code copies are on (64 KB at most).
  Nothing else from your computer.
  It is sent after you see your result (3 seconds at most). Without internet the judge works as usual and sends
  later ("... waiting to be sent to your teacher"). With both turned off, judging works exactly the same.
  Commands (in a set folder; on Windows type python instead of python3)
    python3 ../Judge/judge.py --report status        who you are logged in as, login file, last send, results waiting
    python3 ../Judge/judge.py --report off           stop sending scores (--report on starts again)
    python3 ../Judge/judge.py --sync off             stop keeping code copies (--sync on starts again)
    python3 ../Judge/judge.py --login <name>-XXXX    log in or change account; --logout logs out (your files stay)
  Moving to a new computer
    a) Online (code copies must have been on): install the package on the new computer, judge any problem and
       enter the same code; the judge offers to copy your code there. Later: python3 ../Judge/judge.py --pull
    b) Offline: on the old computer run python3 ../Judge/judge.py --backup (it makes
       <package>_backup_<date-time>.zip next to the Judge folder), copy the zip to the new computer and run
       python3 ../Judge/judge.py --restore <zip file>
    Neither one overwrites a file that already has code: an empty file gets its code back; if there is other code
    in it, the copy goes to <set folder>/old/<problem>_cloud_<date>.cpp (from a zip: _backup_), so you can compare
    and choose.
  Shared computer: put your own code on one line in Judge/.student; this package then uses that file instead.

การอัปเดต: เมื่อต่ออินเทอร์เน็ต judge จะอัปเดตตัวเองจาก GitHub อัตโนมัติ (ตรวจสอบไม่เกินทุก 10 นาที ไฟล์ .cpp ของคุณ
จะไม่ถูกแก้) บังคับตรวจสอบทันที: make update หรือ judge update (Windows) หรือแบบยาว python3 ../Judge/judge.py --update  (เลขเวอร์ชันแสดงในกรอบหัวเรื่อง)
ถ้าอัปเดตไม่สำเร็จ judge จะบอกสาเหตุสั้น ๆ หนึ่งบรรทัด แล้วตรวจโค้ดด้วยเวอร์ชันเดิมตามปกติ ลองใหม่ภายหลังด้วย make update
(เช่น เมื่อเน็ตเร็วขึ้น หรือหลังปิดไฟล์ PDF ที่เปิดค้างไว้) ไฟล์ที่ดาวน์โหลดเสร็จแล้วจะไม่ต้องโหลดซ้ำ
ถ้าสงสัยว่าไฟล์ของ judge เสีย: python3 ../Judge/judge.py --repair  (ตรวจทุกไฟล์ จึงช้ากว่า --update)
