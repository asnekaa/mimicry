import os
import json
import asyncio
from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.event.filter import EventMessageType
from astrbot.api.star import Context, Star, register
from astrbot.api import logger

@register("mimicry", "ASneka", "机拟态没？让AI学习群友说话", "1.0.0")
class MimicryPlugin(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        
        # 【持久化设计】定义记忆文件的存储路径（保存在当前插件目录下）
        self.data_file = os.path.join(os.path.dirname(__file__), "mimicry_data.json")
        
        self.learning_threshold = 10
        
        # 初始化内存变量
        self.memory_pool = []
        self.bot_memory_pool =[]
        self.current_dynamic_prompt = ""
        
        # 插件启动时，从本地加载“前世记忆”
        self.load_memory()

    def load_memory(self):
        """【AI概念：加载权重 (Load Checkpoint)】"""
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.memory_pool = data.get("memory_pool",[])
                    self.bot_memory_pool = data.get("bot_memory_pool",[])
                    self.current_dynamic_prompt = data.get("current_dynamic_prompt", "")
                logger.info(f"[Mimicry] 成功加载记忆！当前性格：{self.current_dynamic_prompt}")
            except Exception as e:
                logger.error(f"[Mimicry] 读取记忆文件失败，将使用空白状态: {e}")

    def save_memory(self):
        """【AI概念：保存检查点 (Save Checkpoint)】"""
        data = {
            "memory_pool": self.memory_pool,
            "bot_memory_pool": self.bot_memory_pool,
            "current_dynamic_prompt": self.current_dynamic_prompt
        }
        try:
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
        except Exception as e:
            logger.error(f"[Mimicry] 保存记忆文件失败: {e}")

    async def initialize(self):
        logger.info("[Mimicry] 拟态插件已就绪，开始观察群聊生态...")

    @filter.event_message_type(EventMessageType.ALL)
    async def collect_chat_data(self, event: AstrMessageEvent):
        """数据收集与清洗"""
        message_text = event.message_str.strip() if event.message_str else ""
        
        if not message_text or message_text.startswith("/"):
            return
            
        sender_name = event.get_sender_name()
        sender_id = event.get_sender_id()
        self_id = event.message_obj.self_id
        
        # 收集数据
        if sender_id == self_id:
            self.bot_memory_pool.append(f"Bot当前发言: {message_text}")
        else:
            self.memory_pool.append(f"{sender_name}: {message_text}")
            logger.debug(f"[Mimicry] 收集语料 ({len(self.memory_pool)}/{self.learning_threshold})")

        # 每次收集完顺手保存一下，防止突然断电丢失数据
        self.save_memory()

        if len(self.memory_pool) >= self.learning_threshold:
            asyncio.create_task(self.trigger_evolution(event))

    async def trigger_evolution(self, event: AstrMessageEvent):
        """调用 LLM 进行特征提取与反思"""
        logger.info("[Mimicry] 记忆池已满，开始顿悟（特征提取与自我反思）...")
        
        group_data = list(self.memory_pool)
        bot_data = list(self.bot_memory_pool)
        self.memory_pool.clear()
        self.bot_memory_pool.clear()
        self.save_memory() # 清空后立即保存状态

        analysis_prompt = f"""
你是一个专业的语言学家和角色扮演指导。请分析以下群聊记录，并提取群友的语言风格。
【群友真实聊天记录】：
{group_data}

【你（Bot）最近的聊天记录】：
{bot_data}

请对比两者的差异，并生成一段 System Prompt（系统提示词），用于指导你自己未来的发言，让你更像这个群的群友。
要求：
1. 提取群友常用的语气词、口头禅、句式结构（如：喜欢用短句、喜欢发问号等）。
2. 指出你自身发言中不够“群友化”的地方（如：太官方、太啰嗦），并给出改进要求。
3. 必须以纯 JSON 格式输出，包含一个字段 "dynamic_prompt"（字符串类型）。不要输出任何 Markdown 标记。
示例格式：{{"dynamic_prompt": "你现在是一个抽象群友。请多用短句，句末喜欢加'草'或'啊这'。不要像AI一样有礼貌，说话要随性一点。"}}
"""
        try:
            # 使用 # type: ignore 压制 VSCode 的类型检查警告
            provider_id = await self.context.get_current_chat_provider_id(umo=event.unified_msg_origin) # type: ignore
            llm_resp = await self.context.llm_generate(chat_provider_id=provider_id, prompt=analysis_prompt) # type: ignore
            
            result_text = llm_resp.completion_text.strip()
            
            if result_text.startswith("```"):
                result_text = result_text.strip("`").replace("json\n", "", 1)
                
            data = json.loads(result_text)
            new_prompt = data.get("dynamic_prompt", "")
            
            if new_prompt:
                self.current_dynamic_prompt = new_prompt
                self.save_memory() # 习得新性格后保存到本地
                logger.info(f"[Mimicry] 进化成功！习得新性格：{self.current_dynamic_prompt}")
            
        except json.JSONDecodeError:
            logger.error(f"[Mimicry] 进化失败：大模型返回的不是合法 JSON。返回内容: {result_text}")
        except Exception as e:
            logger.error(f"[Mimicry] 进化过程中发生错误：{e}")

    @filter.on_llm_request()
    async def inject_personality(self, event: AstrMessageEvent, req):
        """在 Bot 回复群友之前，将习得的性格注入到大模型的 System Prompt 中。"""
        if self.current_dynamic_prompt:
            injection = f"\n\n【动态习得性格（请严格模仿）】\n{self.current_dynamic_prompt}"
            req.system_prompt += injection

    async def terminate(self):
        """插件卸载时的清理工作"""
        logger.info("[Mimicry] 插件被卸载，保存最后的记忆...")
        self.save_memory()