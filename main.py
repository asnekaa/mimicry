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
        
        # 【AI工程规范：类型注解 Type Hinting】
        # 明确声明变量类型，消除 Pylance 的 NoneType 警告
        self.memory_pool: list[str] = []
        self.bot_memory_pool: list[str] =[]
        self.current_dynamic_prompt: str = ""
        self.learning_threshold: int = 50

    async def initialize(self):
        """异步加载与配置绑定"""
        logger.info(f"[{self.name}] 拟态插件开始初始化...")
        
        # 读取可视化配置
        self.learning_threshold = getattr(self, "config", {}).get("learning_threshold", 50)
        
        # 从 KV 存储加载记忆，使用 `or[]` 确保即使返回 None 也会转为空列表
        # 使用 # type: ignore 告诉 Pylance：“我知道这里取出来的是什么，不用你管”
        self.memory_pool = await self.get_kv_data("memory_pool",[]) or[]  # type: ignore
        self.bot_memory_pool = await self.get_kv_data("bot_memory_pool", []) or[]  # type: ignore
        self.current_dynamic_prompt = await self.get_kv_data("current_dynamic_prompt", "") or ""  # type: ignore
        
        logger.info(f"[{self.name}] 记忆加载完毕！当前学习阈值: {self.learning_threshold}")
        if self.current_dynamic_prompt:
            logger.info(f"[{self.name}] 当前习得性格: {self.current_dynamic_prompt}")

    async def save_memory(self):
        """异步检查点保存"""
        await self.put_kv_data("memory_pool", self.memory_pool)
        await self.put_kv_data("bot_memory_pool", self.bot_memory_pool)
        await self.put_kv_data("current_dynamic_prompt", self.current_dynamic_prompt)

    # ==================== 指令交互区 ====================
    
    @filter.command("mimicry status")
    async def mimicry_status(self, event: AstrMessageEvent):
        """查看当前拟态状态"""
        msg = (
            f"📊 【Mimicry 拟态状态面板】\n"
            f"🧠 当前习得性格：\n{self.current_dynamic_prompt or '暂无（还不够了解你们）'}\n\n"
            f"📈 语料收集进度：\n"
            f"- 群友语料：{len(self.memory_pool)} / {self.learning_threshold}\n"
            f"- Bot语料：{len(self.bot_memory_pool)}"
        )
        yield event.plain_result(msg)

    @filter.command("mimicry reset")
    async def mimicry_reset(self, event: AstrMessageEvent):
        """重置拟态记忆"""
        self.memory_pool.clear()
        self.bot_memory_pool.clear()
        self.current_dynamic_prompt = ""
        await self.save_memory()
        yield event.plain_result("🧹 物理洗脑完成！已清空所有记忆和习得的性格，回归出厂设置。")

    # ==================== 核心逻辑区 ====================

    @filter.event_message_type(EventMessageType.ALL)
    async def collect_chat_data(self, event: AstrMessageEvent):
        """数据收集与清洗"""
        message_text = event.message_str.strip() if event.message_str else ""
        
        if not message_text or message_text.startswith("/"):
            return
            
        sender_name = event.get_sender_name()
        sender_id = event.get_sender_id()
        self_id = event.message_obj.self_id
        
        if sender_id == self_id:
            self.bot_memory_pool.append(f"Bot当前发言: {message_text}")
        else:
            self.memory_pool.append(f"{sender_name}: {message_text}")
            logger.debug(f"[{self.name}] 收集语料 ({len(self.memory_pool)}/{self.learning_threshold})")

        await self.save_memory()

        if len(self.memory_pool) >= self.learning_threshold:
            asyncio.create_task(self.trigger_evolution(event))

    async def trigger_evolution(self, event: AstrMessageEvent):
        """调用 LLM 进行特征提取与反思"""
        logger.info(f"[{self.name}] 记忆池已满，开始顿悟（特征提取与自我反思）...")
        
        group_data = list(self.memory_pool)
        bot_data = list(self.bot_memory_pool)
        self.memory_pool.clear()
        self.bot_memory_pool.clear()
        await self.save_memory()

        analysis_prompt = f"""
你是一个专业的语言学家和角色扮演指导。请分析以下群聊记录，并提取群友的语言风格。
【群友真实聊天记录】：
{group_data}

【你（Bot）最近的聊天记录】：
{bot_data}

请对比两者的差异，并生成一段 System Prompt（系统提示词），用于指导你自己未来的发言，让你更像这个群的群友。
要求：
1. 提取群友常用的语气词、口头禅、句式结构。
2. 指出你自身发言中不够“群友化”的地方，并给出改进要求。
3. 必须以纯 JSON 格式输出，包含一个字段 "dynamic_prompt"（字符串类型）。不要输出任何 Markdown 标记。
示例格式：{{"dynamic_prompt": "你现在是一个抽象群友。请多用短句，句末喜欢加'草'或'啊这'。不要像AI一样有礼貌，说话要随性一点。"}}
"""
        try:
            provider_id = await self.context.get_current_chat_provider_id(umo=event.unified_msg_origin) # type: ignore
            llm_resp = await self.context.llm_generate(chat_provider_id=provider_id, prompt=analysis_prompt) # type: ignore
            
            result_text = llm_resp.completion_text.strip()
            
            if result_text.startswith("```"):
                result_text = result_text.strip("`").replace("json\n", "", 1)
                
            data = json.loads(result_text)
            new_prompt = data.get("dynamic_prompt", "")
            
            if new_prompt:
                self.current_dynamic_prompt = new_prompt
                await self.save_memory()
                logger.info(f"[{self.name}] 进化成功！习得新性格：{self.current_dynamic_prompt}")
                
        except json.JSONDecodeError:
            logger.error(f"[{self.name}] 进化失败：大模型返回的不是合法 JSON。返回内容: {result_text}")
        except Exception as e:
            logger.error(f"[{self.name}] 进化过程中发生错误：{e}")

    @filter.on_llm_request()
    async def inject_personality(self, event: AstrMessageEvent, req):
        """动态注入习得的性格"""
        if self.current_dynamic_prompt:
            injection = f"\n\n【动态习得性格（请严格模仿）】\n{self.current_dynamic_prompt}"
            req.system_prompt += injection

    async def terminate(self):
        """插件卸载时的清理工作"""
        logger.info(f"[{self.name}] 插件被卸载，保存最后的记忆...")
        await self.save_memory()