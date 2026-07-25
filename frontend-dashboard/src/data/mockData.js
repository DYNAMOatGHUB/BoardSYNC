export const mockLectures = [
  {
    id: "lec-101",
    title: "Operating Systems — OS Foundations & Kernel Architecture",
    code: "CS-401",
    faculty: "Dr. Arvind Ramesh",
    department: "Computer Science & Engineering",
    date: "2026-07-24",
    time: "10:00 AM - 11:30 AM",
    duration: "45 mins",
    score: 87,
    status: "Completed",
    videoUrl: "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4",
    boardStatesCount: 4,
    legibilityScore: "High",
    paceScore: "Moderate (30 SSIM states/45 min)",
    coverageScore: "87/100 (5/6 Topics)",
    audioClarity: "Clear (Silero VAD + Whisper ASR)",
    boardStates: [
      {
        id: "bs-1",
        timestamp: "02m_15s",
        timeSeconds: 135,
        ssimStability: 0.984,
        topic: "Kernel Mode vs User Mode Architecture",
        latexEquations: [
          "\\text{Syscall Vector: } \\text{INT } 0x80 \\implies \\text{Switch to Ring 0}",
          "P_{\\text{cpu}} = \\frac{T_{\\text{exec}}}{T_{\\text{total}}} \\times 100\\%"
        ],
        description: "Control Flow Diagram showing User Space -> System Call Interface -> Kernel Subsystems (Process, Memory, VFS) -> Hardware.",
        rawTranscription: "System Call Flow: User App calls read() -> Traps to Kernel Mode (Ring 0) via interrupt 0x80 -> Kernel checks permissions -> Interacts with Storage Hardware -> Returns to Ring 3."
      },
      {
        id: "bs-2",
        timestamp: "06m_03s",
        timeSeconds: 363,
        ssimStability: 0.991,
        topic: "CPU Scheduling Algorithms & Turnaround Time",
        latexEquations: [
          "T_{\\text{turnaround}} = T_{\\text{completion}} - T_{\\text{arrival}}",
          "T_{\\text{waiting}} = T_{\\text{turnaround}} - T_{\\text{burst}}"
        ],
        description: "Gantt chart illustrating Shortest Job First (SJF) preemptive scheduling with 4 processes: P1(0,8), P2(1,4), P3(2,9), P4(3,5).",
        rawTranscription: "Average Waiting Time calculation for SJF: P1: 0ms, P2: 7ms, P3: 15ms. Total Avg Waiting = 7.33 ms."
      },
      {
        id: "bs-3",
        timestamp: "18m_40s",
        timeSeconds: 1120,
        ssimStability: 0.979,
        topic: "Semaphores & Dining Philosophers Solution",
        latexEquations: [
          "\\text{wait}(S): \\quad \\mathbf{while } S \\le 0 \\text{ do nothing}; \\quad S \\gets S - 1;",
          "\\text{signal}(S): \\quad S \\gets S + 1;"
        ],
        description: "Code snippet on board depicting mutex lock acquisition and condition variables to prevent deadlock.",
        rawTranscription: "To prevent deadlock in dining philosophers, pick up left fork first unless philosopher index is odd."
      },
      {
        id: "bs-4",
        timestamp: "34m_12s",
        timeSeconds: 2052,
        ssimStability: 0.988,
        topic: "Page Replacement Algorithms (LRU vs FIFO)",
        latexEquations: [
          "\\text{Page Fault Ratio} = \\frac{\\text{Faults}}{\\text{Total Memory References}} = \\frac{9}{12} = 75\\%"
        ],
        description: "Memory matrix frame breakdown showing Belady's Anomaly in FIFO page replacement with 3 vs 4 frames.",
        rawTranscription: "FIFO page replacement exhibits Belady Anomaly where adding frames increases page faults!"
      }
    ],
    evaluationReport: {
      overview: "Dr. Arvind Ramesh demonstrated high board legibility and structured delivery of Core OS principles. Board states were clean with key equations formatted clearly.",
      strengths: [
        "Excellent mathematical derivation of CPU Scheduling waiting times.",
        "Clear demarcation of Kernel Space (Ring 0) and User Space (Ring 3).",
        "Consistent board usage with SSIM stability indices above 0.98."
      ],
      areasForImprovement: [
        "Topic 'Virtual Memory Page Table Walks' was rushed in the final 5 minutes.",
        "Consider using color markers for process state transitions in diagrams."
      ],
      topicCoverageMatrix: [
        { topic: "Kernel & Syscalls", covered: true, timeSpent: "12 min" },
        { topic: "CPU Scheduling Algorithms", covered: true, timeSpent: "14 min" },
        { topic: "Semaphores & Concurrency", covered: true, timeSpent: "10 min" },
        { topic: "Page Replacement (LRU/FIFO)", covered: true, timeSpent: "8 min" },
        { topic: "TLB & Page Tables", covered: false, timeSpent: "1 min (Skipped)" }
      ]
    }
  },
  {
    id: "lec-102",
    title: "Deep Learning — Convolutional Neural Networks & Backprop",
    code: "AI-602",
    faculty: "Prof. Sunita Sharma",
    department: "Artificial Intelligence & Data Science",
    date: "2026-07-23",
    time: "02:00 PM - 03:30 PM",
    duration: "60 mins",
    score: 92,
    status: "Completed",
    videoUrl: "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4",
    boardStatesCount: 6,
    legibilityScore: "Very High",
    paceScore: "Optimal (38 SSIM states/60 min)",
    coverageScore: "92/100 (6/6 Topics)",
    audioClarity: "Crystal Clear",
    boardStates: [
      {
        id: "bs-201",
        timestamp: "05m_10s",
        timeSeconds: 310,
        ssimStability: 0.995,
        topic: "Cross-Entropy Loss & Softmax Derivation",
        latexEquations: [
          "\\mathcal{L}(\\theta) = - \\sum_{i=1}^{C} y_i \\log(\\hat{y}_i)",
          "\\hat{y}_i = \\frac{e^{z_i}}{\\sum_{j=1}^{C} e^{z_j}}"
        ],
        description: "Derivation of loss gradient with respect to pre-activation logits z_i.",
        rawTranscription: "Notice how the derivative simplifies cleanly to (y_hat - y) when cross entropy is paired with softmax!"
      }
    ],
    evaluationReport: {
      overview: "Outstanding lecture on CNN feature map calculations and gradient flow.",
      strengths: ["Comprehensive board derivations", "Interactive student Q&A integration"],
      areasForImprovement: ["Slight audio echo around minute 42"],
      topicCoverageMatrix: [
        { topic: "CNN Architecture", covered: true, timeSpent: "15 min" },
        { topic: "Backpropagation Math", covered: true, timeSpent: "25 min" }
      ]
    }
  }
];

export const mockPipelineStatus = {
  vision: {
    name: "pipeline-vision",
    status: "Active ✅",
    engine: "Qwen2.5-VL-7B-Instruct (4-bit)",
    vramUsed: "7.8 GB / 12 GB",
    ssimThreshold: "0.98 (Motion) / 0.95 (Change)",
    fpsExtracted: "30 FPS -> Stable State Filtering"
  },
  audio: {
    name: "pipeline-audio",
    status: "Active ✅",
    engine: "Silero VAD + PyTorch Diarization + Whisper-Turbo ASR",
    sampleRate: "16 kHz Mono",
    latency: "1.2s per audio chunk"
  },
  reasoning: {
    name: "pipeline-reasoning",
    status: "Ready ⚡",
    engine: "BoardSYNC Scorecard Evaluator",
    metricsEvaluated: "Legibility, Coverage, Teaching Pace, Pedagogical Structure"
  },
  edgeApk: {
    name: "edge-apk",
    status: "2 Classroom Nodes Connected 📱",
    devices: [
      { id: "NODE-CAM-01", room: "Hall A-101", battery: "98%", streaming: true },
      { id: "NODE-CAM-02", room: "Lab CS-3", battery: "84%", streaming: true }
    ]
  }
};
